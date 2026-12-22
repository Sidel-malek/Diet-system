"""Prepare the site's data from data/cleaned_recipes_.csv.

    python build_data.py

Creates:
- the "recipes" table (texts and nutrition) in DATABASE_URL, by default the
  SQLite file data/recipes.db;
- data/index.npz, the compact numeric index used to search recipes in memory.

Run it once after installing, and again whenever the CSV changes.
"""
import csv
import re
from collections import Counter

import numpy as np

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
# The dataset also contains recipes for animals
PET_FOOD = re.compile(
    r"\b(?:dog|cat|pet|puppy|kitty) (?:food|treats?|biscuits?|cookies?)\b|\bfor (?:dogs|cats|pets)\b",
    re.IGNORECASE,
)
MEAL_CODES = {'Breakfast': 1, 'Dinner_Lunch': 2}  # 0 = never suggested in a diet


def read_rows():
    with open(CSV_PATH, encoding='utf-8', newline='') as file:
        for row in csv.DictReader(file):
            row['RecipeId'] = int(row['RecipeId'])
            for column in NUMBER_COLUMNS:
                row[column] = float(row[column])
            yield row


def meal_code(row):
    if (row['RecipeCategory'] in NOT_A_MEAL or PET_FOOD.search(row['Name'])
            or any(row[column] > limit for column, limit in MEAL_LIMITS.items())):
        return 0
    return MEAL_CODES.get(row['MealType'], 0)


def build():
    ids, healthy, meals, macros, nutrition = [], [], [], [], []
    categories, ingredient_lists, vocabulary = {}, {}, {}
    category_codes, list_codes = [], []
    token_codes, token_rows, token_counts, norms = [], [], [], []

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
            norms.append(sum(count * count for count in counts.values()) ** 0.5)
        if batch:
            connection.execute(recipes.insert(), batch)

    # Standardised so that every nutrient weighs the same
    nutrition = np.array(nutrition)
    nutrition = (nutrition - nutrition.mean(axis=0)) / nutrition.std(axis=0)

    # For each ingredient, the recipes that contain it:
    # ingredient_rows[ingredient_starts[k]:ingredient_starts[k + 1]]
    token_codes = np.array(token_codes)
    order = np.argsort(token_codes, kind='stable')
    starts = np.concatenate([[0], np.cumsum(np.bincount(token_codes, minlength=len(vocabulary)))])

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
        ingredient_starts=starts.astype(np.int32),
        ingredient_rows=np.array(token_rows, dtype=np.int32)[order],
        ingredient_counts=np.array(token_counts, dtype=np.int16)[order],
        ingredient_norms=np.array(norms, dtype=np.float32),
    )
    print(f"{len(ids)} recipes saved in {engine.url.render_as_string(hide_password=True)}")
    print(f"Index saved in {INDEX_PATH}")


if __name__ == '__main__':
    build()
