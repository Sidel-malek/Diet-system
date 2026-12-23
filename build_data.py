"""Prepare the site's data from data/cleaned_recipes_.csv.

    python build_data.py

Creates:
- the "recipes" table (texts and nutrition) in DATABASE_URL, by default the
  SQLite file data/recipes.db;
- data/index.npz, the compact numeric index used to search recipes in memory.

Run it once after installing, and again whenever the CSV changes.
"""
import csv
import hashlib
import html
import os
import re
import time
import urllib.request
from collections import Counter

import numpy as np

import french
from database import BASE_DIR, NUMBER_COLUMNS, engine, metadata, recipes

CSV_PATH = BASE_DIR / 'data/cleaned_recipes_.csv'
INDEX_PATH = BASE_DIR / 'data/index.npz'
BATCH = 5000

# Order used by the diet calculator
MACRO_COLUMNS = ['Calories', 'ProteinContent', 'FatContent', 'CarbohydrateContent']
# Nutrition compared to find similar recipes
SIMILARITY_COLUMNS = ['Calories', 'FatContent', 'SaturatedFatContent', 'CholesterolContent',
                      'SodiumContent', 'CarbohydrateContent', 'FiberContent', 'SugarContent',
                      'ProteinContent']

# Per-meal limits, same values as the HealthStatus label. Carbohydrates are left
# out: the label's 50 g limit contradicts a diet with 60% of calories from carbs.
MEAL_LIMITS = {
    'FatContent': 35,
    'SaturatedFatContent': 20,
    'CholesterolContent': 100,
    'SodiumContent': 1500,
    'SugarContent': 20,
}
# Categories labelled as breakfast/lunch/dinner that are not actually meals
NOT_A_MEAL = {'Bar Cookie', 'Salad Dressings', 'Spaghetti Sauce',
              'Frozen Desserts', 'Desserts Fruit', 'Tarts'}
# The dataset also contains recipes for animals: they are left out of the site
PET_FOOD = re.compile(
    r"\b(?:dog|cat|pet|puppy|kitty) (?:food|treats?|biscuits?|cookies?)\b|\bfor (?:dogs|cats|pets)\b",
    re.IGNORECASE,
)
MEAL_CODES = {'Breakfast': 1, 'Dinner_Lunch': 2}  # 0 = other


def download(url, path, attempts=8, attempt_seconds=600):
    """Download a big file, continuing where it stopped when the connection breaks."""
    path.unlink(missing_ok=True)
    for attempt in range(1, attempts + 1):
        done = path.stat().st_size if path.exists() else 0
        request = urllib.request.Request(url, headers={'Range': f'bytes={done}-'} if done else {})
        started = shown = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                if done and response.status != 206:  # the server starts again from zero
                    done = 0
                total = done + int(response.headers['Content-Length'])
                with open(path, 'ab' if done else 'wb') as file:
                    while block := response.read1(1 << 20):
                        file.write(block)
                        done += len(block)
                        if time.monotonic() - shown > 15:
                            shown = time.monotonic()
                            print(f"{done >> 20} / {total >> 20} MB", flush=True)
                        if time.monotonic() - started > attempt_seconds:
                            raise TimeoutError("too slow")
            if done == total:
                return
            print(f"Attempt {attempt}: connection closed early", flush=True)
        except OSError as error:
            print(f"Attempt {attempt}: {error!r}", flush=True)
        time.sleep(min(2 ** attempt, 20))
    raise RuntimeError(f"Could not download {url}")


def download_csv():
    """Some hosts copy the repository without Git LFS: the CSV is then a small pointer file.

    The real file is downloaded from CSV_URL and compared with the checksum in the pointer.
    """
    with open(CSV_PATH, 'rb') as file:
        start = file.read(200)
    if not start.startswith(b'version https://git-lfs'):
        return
    url = os.environ.get('CSV_URL')
    if not url:
        raise RuntimeError("The CSV was not downloaded. Run git lfs pull, or set CSV_URL.")
    expected = re.search(rb'oid sha256:([0-9a-f]{64})', start)[1].decode()
    print(f"Downloading {url}", flush=True)
    partial = CSV_PATH.with_suffix('.partial')
    download(url, partial)
    with open(partial, 'rb') as file:
        actual = hashlib.file_digest(file, 'sha256').hexdigest()
    if actual != expected:
        partial.unlink()
        raise RuntimeError("The downloaded CSV does not match the expected checksum.")
    partial.replace(CSV_PATH)


def read_rows():
    with open(CSV_PATH, encoding='utf-8', newline='') as file:
        for row in csv.DictReader(file):
            if PET_FOOD.search(row['Name']):
                continue
            row['RecipeId'] = int(row['RecipeId'])
            for column in NUMBER_COLUMNS:
                row[column] = float(row[column])
            yield row


def meal_code(row):
    """Meal the recipe can be suggested for in a diet, 0 for none."""
    if (row['RecipeCategory'] in NOT_A_MEAL
            or any(row[column] > limit for column, limit in MEAL_LIMITS.items())):
        return 0
    return MEAL_CODES.get(row['MealType'], 0)


def group_by_code(codes):
    """Start of each code's group once sorted, and the order that sorts them."""
    codes = np.array(codes)
    starts = np.concatenate([[0], np.cumsum(np.bincount(codes))]).astype(np.int32)
    return starts, np.argsort(codes, kind='stable')


def build():
    ids, healthy, meals, macros, nutrition = [], [], [], [], []
    categories, ingredient_lists, vocabulary = {}, {}, {}
    category_codes, list_codes = [], []
    token_codes, token_rows, token_counts, norms = [], [], [], []
    meal_types, cook_minutes, ratings = [], [], []
    words, word_codes, word_rows, word_in_name = {}, [], [], []

    # One transaction: if anything fails, the previous table is kept.
    with engine.begin() as connection:
        metadata.drop_all(connection)
        metadata.create_all(connection)
        batch = []
        for position, row in enumerate(read_rows()):
            batch.append(row)
            if len(batch) == BATCH:
                connection.execute(recipes.insert(), batch)
                batch = []

            ids.append(row['RecipeId'])
            healthy.append(row['HealthStatus'] == 'Healthy')
            meals.append(meal_code(row))
            macros.append([row[column] for column in MACRO_COLUMNS])
            nutrition.append([row[column] for column in SIMILARITY_COLUMNS])
            category_codes.append(categories.setdefault(row['RecipeCategory'], len(categories)))
            text = row['RecipeIngredientParts']
            list_codes.append(ingredient_lists.setdefault(text, len(ingredient_lists)))

            counts = Counter(text.lower().split(', '))
            for token, count in counts.items():
                token_codes.append(vocabulary.setdefault(token, len(vocabulary)))
                token_rows.append(position)
                token_counts.append(count)
            meal_types.append(MEAL_CODES.get(row['MealType'], 0))
            cook_minutes.append(french.minutes(row['CookTime']) or 0)
            ratings.append(row['AggregatedRating'])
            name_words = french.english_words(html.unescape(row['Name']))
            for word in name_words | french.english_words(text):
                word_codes.append(words.setdefault(word, len(words)))
                word_rows.append(position)
                word_in_name.append(word in name_words)
            norms.append(sum(count * count for count in counts.values()) ** 0.5)
        if batch:
            connection.execute(recipes.insert(), batch)

    # Standardised so that every nutrient weighs the same
    nutrition = np.array(nutrition)
    nutrition = (nutrition - nutrition.mean(axis=0)) / nutrition.std(axis=0)

    # For each ingredient, the recipes that contain it:
    # ingredient_rows[ingredient_starts[k]:ingredient_starts[k + 1]]
    starts, order = group_by_code(token_codes)
    # Same layout for the words of names and ingredients, used by the search box
    word_starts, word_order = group_by_code(word_codes)

    np.savez_compressed(
        INDEX_PATH,
        recipe_ids=np.array(ids, dtype=np.int32),
        healthy=np.array(healthy),
        meals=np.array(meals, dtype=np.int8),
        macros=np.array(macros, dtype=np.float32),
        nutrition=nutrition.astype(np.float32),
        categories=np.array(category_codes, dtype=np.int16),
        ingredient_lists=np.array(list_codes, dtype=np.int32),
        ingredient_names=np.array(list(vocabulary)),
        ingredient_starts=starts,
        ingredient_rows=np.array(token_rows, dtype=np.int32)[order],
        ingredient_counts=np.array(token_counts, dtype=np.int16)[order],
        ingredient_norms=np.array(norms, dtype=np.float32),
        meal_types=np.array(meal_types, dtype=np.int8),
        minutes=np.array(cook_minutes, dtype=np.int32),
        ratings=np.array(ratings, dtype=np.float32),
        words=np.array(list(words)),
        word_starts=word_starts,
        word_rows=np.array(word_rows, dtype=np.int32)[word_order],
        word_in_name=np.array(word_in_name)[word_order],
    )
    print(f"{len(ids)} recipes saved in {engine.url.render_as_string(hide_password=True)}")
    print(f"Index saved in {INDEX_PATH}")


if __name__ == '__main__':
    download_csv()
    build()
