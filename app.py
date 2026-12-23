import ast
import html
import math
import os
import re

from flask import Flask, abort, render_template, request

import french
import search
from database import get_recipes  # also loads .env

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY')
if not app.secret_key:
    raise RuntimeError(
        "SECRET_KEY is missing. Copy .env.example to .env and set a random value."
    )
app.config.update(
    MAX_CONTENT_LENGTH=64 * 1024,
    SESSION_COOKIE_SAMESITE='Lax',
    # Set COOKIE_SECURE=1 once the site is served over HTTPS.
    SESSION_COOKIE_SECURE=os.environ.get('COOKIE_SECURE') == '1',
)


@app.after_request
def security_headers(response):
    # Everything the pages use is served by the site itself
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'")
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'same-origin'
    return response


# ---------------------------------------------------------------------------
# Display helpers
# ---------------------------------------------------------------------------

app.add_template_filter(french.category, 'categorie')
app.add_template_filter(french.duration, 'duree')


@app.template_filter('clean')
def clean_text(value):
    """The dataset contains HTML entities such as '&amp;'."""
    return html.unescape(str(value))


@app.template_filter('nombre')
def french_number(value, decimals=0):
    """1234.5 -> '1 235', or '1 234,5' with one decimal."""
    return f"{value:,.{decimals}f}".replace(',', '\u202f').replace('.', ',')


def parse_list(value):
    """Turn a stored "['a', 'b']" string into a real list."""
    try:
        parsed = ast.literal_eval(value)
    except (ValueError, SyntaxError, TypeError):
        return [value] if isinstance(value, str) and value else []
    return [str(item) for item in parsed] if isinstance(parsed, (list, tuple)) else [str(parsed)]


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

@app.route('/')
def home():
    return render_template('index.html', recipes=get_recipes(search.random_healthy(6)))


PER_PAGE = 24


@app.route('/recettes')
def recipe_list():
    args = request.args
    filters = {
        'q': args.get('q', '').strip()[:200],
        'repas': args.get('repas') if args.get('repas') in search.MEAL_FILTERS else None,
        'calories': args.get('calories', type=int),
        'temps': args.get('temps', type=int),
        'saine': '1' if args.get('saine') == '1' else None,
        'tri': args.get('tri') if args.get('tri') in search.SORTS else None,
    }
    ids, total, unknown, page = search.find_recipes(
        filters['q'], filters['repas'], filters['calories'], filters['temps'],
        bool(filters['saine']), filters['tri'], args.get('page', 1, type=int), PER_PAGE)
    return render_template(
        'recipes.html', filters=filters, recipes=get_recipes(ids), total=total, unknown=unknown,
        page=page, pages=math.ceil(total / PER_PAGE),
        active_filters={name: value for name, value in filters.items() if value},
    )


# Limits per portion behind the HealthStatus label of the dataset
EXCESS_LIMITS = [
    ('SugarContent', 20, 'sucres'), ('CarbohydrateContent', 50, 'glucides'),
    ('FatContent', 35, 'lipides'), ('SaturatedFatContent', 20, 'graisses saturées'),
    ('CholesterolContent', 100, 'cholestérol'), ('SodiumContent', 1500, 'sodium'),
    ('ProteinContent', 60, 'protéines'), ('FiberContent', 20, 'fibres'),
]


@app.route('/recettes/<int:recipe_id>')
def recipe_page(recipe_id):
    similar = search.similar_recipes(recipe_id, 6)
    if similar is None:
        abort(404)
    recipe, *others = get_recipes([recipe_id, *similar])

    ingredients = [name for name in recipe['RecipeIngredientParts'].split(', ') if 'character(0' not in name]
    quantities = parse_list(recipe['RecipeIngredientQuantities'])
    if len(quantities) != len(ingredients):
        # The dataset lost some lines: pairing them would give wrong amounts
        quantities = []
        ingredients = list(dict.fromkeys(ingredients))
    return render_template(
        'recipe.html', recipe=recipe, similar=others, ingredients=ingredients, quantities=quantities,
        instructions=parse_list(recipe['RecipeInstructions']),
        excess=[name for column, limit, name in EXCESS_LIMITS if recipe[column] > limit])


# ---------------------------------------------------------------------------
# Health estimate from ingredients
# ---------------------------------------------------------------------------

HEALTH_NEIGHBORS = 50
HEALTHY_FROM = 0.65
UNHEALTHY_UP_TO = 0.45


def split_ingredients(text):
    """Return ({typed: name in the dataset}, [unknown ingredients])."""
    typed = dict.fromkeys(item.strip() for item in re.split(r'[,;\n]', text) if item.strip())
    names = {item: search.find_ingredient(item) for item in typed}
    known = {item: name for item, name in names.items() if name}
    return known, [item for item in names if not names[item]]


def estimate_health(known):
    """Share of healthy recipes among those with the most similar ingredients.

    This is an estimate: ingredients alone say nothing about quantities.
    """
    positions = search.with_similar_ingredients(sorted(set(known)), HEALTH_NEIGHBORS)
    share = float(search.healthy[positions].mean())
    if share >= HEALTHY_FROM:
        label = 'saine'
    elif share <= UNHEALTHY_UP_TO:
        label = 'peu-saine'
    else:
        label = 'incertain'
    return label, round(share * 100), search.recipe_ids[positions[:6]].tolist()


@app.route('/analyse')
def analysis():
    text = request.args.get('ingredients', '')[:2000]
    known, unknown = split_ingredients(text)
    result = recipes = None
    if known:
        label, share, recipe_ids = estimate_health(known.values())
        result = {'label': label, 'share': share}
        recipes = get_recipes(recipe_ids)
    return render_template('analysis.html', ingredients=text, known=known, unknown=unknown,
                           result=result, recipes=recipes)


@app.errorhandler(404)
def not_found(_error):
    return render_template('error.html', title='Page introuvable',
                           message="Cette page n'existe pas ou n'existe plus."), 404


@app.errorhandler(500)
def server_error(_error):
    return render_template('error.html', title='Une erreur est survenue',
                           message='Réessayez dans un instant.'), 500


# ---------------------------------------------------------------------------
# Diet calculator
# ---------------------------------------------------------------------------

ACTIVITY_FACTORS = {
    'sedentary': 1.2,
    'light': 1.375,
    'moderate': 1.55,
    'active': 1.725,
}
MIN_CALORIES = {'male': 1500, 'female': 1200}
MIN_HEALTHY_BMI = 18.5
MEAL_SHARES = {'Petit-déjeuner': 0.25, 'Déjeuner': 0.40, 'Dîner': 0.35}


def parse_diet_form(form):
    """Validate the form. Raises ValueError with a message for the user."""
    def number(name, label, low, high):
        try:
            value = float(form.get(name, '').replace(',', '.'))
        except ValueError:
            raise ValueError(f"{label} : entrez un nombre.") from None
        if not low <= value <= high:  # also rejects nan
            raise ValueError(f"{label} : entrez une valeur entre {low} et {high}.")
        return value

    weight = number('weight', 'Poids actuel (kg)', 30, 300)
    height = number('height', 'Taille (cm)', 120, 230)
    age = number('age', 'Âge', 18, 100)
    goal_weight = number('goal_weight', 'Poids souhaité (kg)', 30, 300)
    sex = form.get('sex')
    if sex not in MIN_CALORIES:
        raise ValueError("Choisissez un sexe.")
    activity = form.get('activity')
    if activity not in ACTIVITY_FACTORS:
        raise ValueError("Choisissez un niveau d'activité.")

    lowest_goal = MIN_HEALTHY_BMI * (height / 100) ** 2
    if goal_weight < weight and goal_weight < lowest_goal:
        raise ValueError(
            f"Ce poids est trop bas pour votre taille : visez au moins {math.ceil(lowest_goal)} kg, "
            "ou parlez-en à un professionnel de santé."
        )
    return weight, height, age, sex, activity, goal_weight


def calculate_daily_calories(weight, height, age, sex, activity, goal_weight):
    """Mifflin-St Jeor x activity, +/- 500 kcal, never below the minimum.

    Returns (calories, whether the minimum was applied).
    """
    bmr = 10 * weight + 6.25 * height - 5 * age + (5 if sex == 'male' else -161)
    calories = bmr * ACTIVITY_FACTORS[activity]
    if goal_weight < weight:
        calories -= 500
    elif goal_weight > weight:
        calories += 500
    minimum = MIN_CALORIES[sex]
    return max(calories, minimum), calories < minimum


def calculate_macronutrients(calories):
    """Grams of protein (15%), fat (25%) and carbohydrates (60%)."""
    return calories * 0.15 / 4, calories * 0.25 / 9, calories * 0.60 / 4


def recommend_meals(meal_type, calories, exclude=()):
    """Recipes whose calories and macros are closest to the target."""
    target = (calories, *calculate_macronutrients(calories))
    return get_recipes(search.closest_meals(meal_type, target, exclude))


@app.route('/programme', methods=['GET', 'POST'])
def diet_plan():
    if request.method == 'GET':
        return render_template('diet.html', form={})

    try:
        profile = parse_diet_form(request.form)
    except ValueError as error:
        return render_template('diet.html', form=request.form, error=str(error)), 400

    daily_calories, minimum_applied = calculate_daily_calories(*profile)
    protein, fat, carbs = calculate_macronutrients(daily_calories)

    meals = []
    used = []
    for name, share in MEAL_SHARES.items():
        calories = daily_calories * share
        meal_type = 'Breakfast' if name == 'Petit-déjeuner' else 'Dinner_Lunch'
        recipes = recommend_meals(meal_type, calories, exclude=used)
        used += [recipe['RecipeId'] for recipe in recipes]
        meals.append({'name': name, 'calories': calories, 'recipes': recipes})

    return render_template(
        'diet.html',
        form=request.form,
        daily_calories=daily_calories,
        minimum_applied=minimum_applied,
        protein_grams=protein,
        fat_grams=fat,
        carb_grams=carbs,
        meals=meals,
    )


if __name__ == '__main__':
    app.run(debug=os.environ.get('FLASK_DEBUG') == '1')
