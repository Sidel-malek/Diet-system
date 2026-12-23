import ast
import html
import math
import os
import re
from datetime import timedelta

from flask import Flask, abort, g, render_template, request
from sqlalchemy import text

import accounts
import demo
import french
import search
import space
from database import get_recipes, users_engine  # also loads .env
from nutrition import (MEAL_SHARES, calculate_daily_calories, calculate_macronutrients,
                       parse_diet_form, recommend_meals)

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
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
)
app.register_blueprint(accounts.bp)
app.register_blueprint(space.bp)
app.register_blueprint(demo.bp)


@app.after_request
def security_headers(response):
    # Everything the pages use is served by the site itself
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'")
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'same-origin'
    if g.get('user'):
        # Personal pages must not stay in the cache of a shared computer
        response.headers['Cache-Control'] = 'private, no-store'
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
        'recipe.html', recipe=recipe, **space.recipe_context(recipe_id), similar=others, ingredients=ingredients, quantities=quantities,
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
    typed = request.args.get('ingredients', '')[:2000]
    known, unknown = split_ingredients(typed)
    result = recipes = None
    if known:
        label, share, recipe_ids = estimate_health(known.values())
        result = {'label': label, 'share': share}
        recipes = get_recipes(recipe_ids)
    return render_template('analysis.html', ingredients=typed, known=known, unknown=unknown,
                           result=result, recipes=recipes)


@app.route('/a-propos')
def about():
    return render_template('about.html', recipe_count=len(search.recipe_ids))


@app.route('/sante')
def health():
    """Called by the host to know whether the site works."""
    get_recipes(search.recipe_ids[:1])
    with users_engine.connect() as connection:
        connection.execute(text('SELECT 1'))
    return 'ok'


@app.errorhandler(404)
def not_found(_error):
    return render_template('error.html', title='Page introuvable',
                           message="Cette page n'existe pas ou n'existe plus."), 404


@app.errorhandler(400)
def bad_request(error):
    return render_template('error.html', title='Demande non valide', message=error.description), 400


@app.errorhandler(500)
def server_error(_error):
    return render_template('error.html', title='Une erreur est survenue',
                           message='Réessayez dans un instant.'), 500


# ---------------------------------------------------------------------------
# Diet calculator
# ---------------------------------------------------------------------------

@app.route('/programme', methods=['GET', 'POST'])
def diet_plan():
    if request.method == 'GET':
        return render_template('diet.html', form=space.saved_profile() if g.user else {})

    try:
        profile = parse_diet_form(request.form)
    except ValueError as error:
        return render_template('diet.html', form=request.form, error=str(error)), 400

    if g.user:
        space.save_profile(*profile)
    daily_calories, minimum_applied = calculate_daily_calories(*profile)
    protein, fat, carbs = calculate_macronutrients(daily_calories)

    meals = []
    used = []
    for name, share in MEAL_SHARES.items():
        calories = daily_calories * share
        recipes = recommend_meals(name, calories, exclude=used)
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
