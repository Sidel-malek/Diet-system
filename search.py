"""In-memory recipe search, on the index created by build_data.py."""
import numpy as np

import french
from database import BASE_DIR

INDEX_PATH = BASE_DIR / 'data/index.npz'
if not INDEX_PATH.exists():
    raise RuntimeError("data/index.npz is missing. Run: python build_data.py")

with np.load(INDEX_PATH) as _file:
    recipe_ids = _file['recipe_ids']
    healthy = _file['healthy']
    _meals = _file['meals']
    _macros = _file['macros']
    _nutrition = _file['nutrition']
    _categories = _file['categories']
    _ingredient_lists = _file['ingredient_lists']
    _starts = _file['ingredient_starts']
    _rows = _file['ingredient_rows']
    _counts = _file['ingredient_counts']
    _norms = _file['ingredient_norms']
    _meal_types = _file['meal_types']
    _minutes = _file['minutes']  # 0 = unknown
    _ratings = _file['ratings']
    _word_starts = _file['word_starts']
    _word_rows = _file['word_rows']
    _word_in_name = _file['word_in_name']
    _words = {word: code for code, word in enumerate(_file['words'].tolist())}
    vocabulary = {name: code for code, name in enumerate(_file['ingredient_names'].tolist())}

_healthy_ids = recipe_ids[healthy]
# Category and ingredient list each add 1 to the squared length
_lengths = np.sqrt((_nutrition ** 2).sum(axis=1) + 2)
_MEAL_POOLS = {'Breakfast': np.flatnonzero(_meals == 1), 'Dinner_Lunch': np.flatnonzero(_meals == 2)}
_POOL_MACROS = {name: _macros[rows] for name, rows in _MEAL_POOLS.items()}


def exists(recipe_id):
    return recipe_id is not None and bool((recipe_ids == recipe_id).any())


def random_healthy(count):
    return np.random.choice(_healthy_ids, count, replace=False)


def similar_recipes(recipe_id, count=10):
    """Closest recipes by nutrition and category (cosine similarity), without itself.

    Returns None when the recipe does not exist.
    """
    found = np.flatnonzero(recipe_ids == recipe_id)
    if not len(found):
        return None
    selected = found[0]
    scores = _nutrition @ _nutrition[selected]
    scores += _categories == _categories[selected]
    scores += _ingredient_lists == _ingredient_lists[selected]
    scores /= _lengths
    scores[selected] = -np.inf
    return recipe_ids[np.argsort(-scores, kind='stable')[:count]]


def with_similar_ingredients(ingredients, count):
    """Positions of the recipes whose ingredients are closest (cosine similarity).

    Every ingredient must be in the vocabulary.
    """
    scores = np.zeros(len(recipe_ids), dtype=np.float32)
    for ingredient in ingredients:
        code = vocabulary[ingredient]
        part = slice(_starts[code], _starts[code + 1])
        scores[_rows[part]] += _counts[part]
    scores /= _norms
    return np.argsort(-scores, kind='stable')[:count]


def closest_meals(meal_type, target, exclude=(), count=5):
    """Recipes closest to target (calories, protein, fat, carbohydrates), in proportion."""
    pool_ids = recipe_ids[_MEAL_POOLS[meal_type]]
    target = np.asarray(target, dtype=np.float32)
    distances = (((_POOL_MACROS[meal_type] - target) / target) ** 2).sum(axis=1)
    distances[np.isin(pool_ids, list(exclude))] = np.inf
    return pool_ids[np.argsort(distances, kind='stable')[:count]]


MEAL_FILTERS = {'petit-dejeuner': 1, 'repas': 2}
SORTS = {
    'calories': _macros[:, 0],
    'proteines': -_macros[:, 1],
}


def find_ingredient(text):
    """Name of a typed ingredient (French or English) in the vocabulary, or None."""
    typed = ' '.join(text.lower().split())
    generic = french.GENERIC_INGREDIENTS.get(french.french_singular(french.plain(text)))
    for name in (generic, french.translate_ingredient(typed), typed, typed + 's', typed.removesuffix('s')):
        if name in vocabulary:
            return name
    return None


def find_recipes(query='', meal=None, max_calories=None, max_minutes=None, only_healthy=False,
                 sort=None, page=1, per_page=24):
    """Search names and ingredients. Returns (recipe ids, total, unknown words, page).

    A page after the last one gives the last one.
    """
    keep = np.ones(len(recipe_ids), dtype=bool)
    in_name = np.zeros(len(recipe_ids), dtype=np.int16)
    unknown = []
    understood = 0
    for typed, words in french.translate_query(query):
        if not all(word in _words for word in words):
            unknown.append(typed)
            continue
        understood += 1
        for word in words:
            code = _words[word]
            part = slice(_word_starts[code], _word_starts[code + 1])
            has_word = np.zeros(len(recipe_ids), dtype=bool)
            has_word[_word_rows[part]] = True
            keep &= has_word
            in_name[_word_rows[part]] += _word_in_name[part]
    if unknown and not understood:
        return [], 0, unknown, 1

    if meal in MEAL_FILTERS:
        keep &= _meal_types == MEAL_FILTERS[meal]
    if max_calories:
        keep &= _macros[:, 0] <= max_calories
    if max_minutes:
        keep &= (_minutes > 0) & (_minutes <= max_minutes)
    if only_healthy:
        keep &= healthy

    rows = np.flatnonzero(keep)
    if sort in SORTS:
        order = np.argsort(SORTS[sort][rows], kind='stable')
    else:  # words found in the name first, then the best rated
        order = np.lexsort((-_ratings[rows], -in_name[rows]))
    page = max(1, min(page, -(-len(rows) // per_page)))
    start = (page - 1) * per_page
    return recipe_ids[rows[order[start:start + per_page]]], len(rows), unknown, page
