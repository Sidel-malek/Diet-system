"""In-memory recipe search, on the index created by build_data.py."""
import numpy as np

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
    vocabulary = {name: code for code, name in enumerate(_file['ingredient_names'].tolist())}

_healthy_ids = recipe_ids[healthy]
# Category and ingredient list each add 1 to the squared length
_lengths = np.sqrt((_nutrition ** 2).sum(axis=1) + 2)
_MEAL_POOLS = {'Breakfast': np.flatnonzero(_meals == 1), 'Dinner_Lunch': np.flatnonzero(_meals == 2)}
_POOL_MACROS = {name: _macros[rows] for name, rows in _MEAL_POOLS.items()}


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
