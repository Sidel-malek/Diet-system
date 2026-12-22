import ast
import html
import math
import os
import re

from flask import Flask, redirect, render_template, request, session, url_for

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

# ---------------------------------------------------------------------------
# Display helpers
# ---------------------------------------------------------------------------

@app.template_filter('clean')
def clean_text(value):
    """The dataset contains HTML entities such as '&amp;'."""
    return html.unescape(str(value))


def parse_list(value):
    """Turn a stored "['a', 'b']" string into a real list."""
    try:
        parsed = ast.literal_eval(value)
    except (ValueError, SyntaxError, TypeError):
        return [value] if isinstance(value, str) and value else []
    return [str(item) for item in parsed] if isinstance(parsed, (list, tuple)) else [str(parsed)]


def render_home(status=200, **context):
    recipes = get_recipes(search.random_healthy(6))
    return render_template('index.html', recipes=recipes, **context), status


@app.route('/')
def home():
    return render_home()


# ---------------------------------------------------------------------------
# Similar recipes
# ---------------------------------------------------------------------------

@app.route('/recommend/<int:recipe_id>')
def recommend(recipe_id):
    """Recommend similar recipes based on the selected recipe ID."""
    similar = search.similar_recipes(recipe_id)
    if similar is None:
        return "Recipe not found", 404

    selected, *recommendations = get_recipes([recipe_id, *similar])
    return render_template(
        'recommendations.html',
        selected_recipe=selected,
        recommendations=recommendations,
    )


# ---------------------------------------------------------------------------
# Health estimate from ingredients
# ---------------------------------------------------------------------------

HEALTH_NEIGHBORS = 50
HEALTHY_FROM = 0.65
UNHEALTHY_UP_TO = 0.45


def split_ingredients(text):
    """Return (known, unknown) ingredients typed by the user."""
    items = [re.sub(r'\s+', ' ', item).strip().lower() for item in re.split(r'[,;\n]', text)]
    items = list(dict.fromkeys(item for item in items if item))
    known = [item for item in items if item in search.vocabulary]
    unknown = [item for item in items if item not in search.vocabulary]
    return known, unknown


def estimate_health(known):
    """Share of healthy recipes among those with the most similar ingredients.

    This is an estimate: ingredients alone say nothing about quantities.
    """
    positions = search.with_similar_ingredients(known, HEALTH_NEIGHBORS)
    share = float(search.healthy[positions].mean())
    if share >= HEALTHY_FROM:
        label = 'Probably healthy'
    elif share <= UNHEALTHY_UP_TO:
        label = 'Probably unhealthy'
    else:
        label = 'Uncertain'
    return label, round(share * 100), search.recipe_ids[positions[:6]].tolist()


@app.route('/predict', methods=['POST'])
def predict():
    ingredients = request.form.get('ingredients', '')
    known, unknown = split_ingredients(ingredients)
    if not known:
        return render_home(
            400,
            ingredients=ingredients,
            error="None of these ingredients were recognised. Use English names "
                  "separated by commas, e.g. chicken, rice, broccoli.",
        )

    label, share, recipes = estimate_health(known)
    session['remaining_recipes'] = recipes
    session['prediction'] = {'label': label, 'share': share}
    return show_recipe(ingredients=ingredients, unknown=unknown)


@app.route('/next_recipe', methods=['POST'])
def next_recipe():
    if not session.get('remaining_recipes') or 'prediction' not in session:
        return redirect(url_for('home'))
    # Move the recipe that was just shown to the end of the list
    recipes = session['remaining_recipes']
    session['remaining_recipes'] = recipes[1:] + recipes[:1]
    return show_recipe()


def show_recipe(**context):
    found = get_recipes(session['remaining_recipes'][:1])
    if not found:  # old session, the recipe no longer exists
        session.clear()
        return redirect(url_for('home'))
    recipe = found[0]
    details = {
        'Name': recipe['Name'],
        'CookTime': recipe['CookTime'],
        'RecipeCategory': recipe['RecipeCategory'],
        'RecipeIngredientParts': recipe['RecipeIngredientParts'],
        'RecipeIngredientQuantities': ', '.join(parse_list(recipe['RecipeIngredientQuantities'])),
        'AggregatedRating': f"{recipe['AggregatedRating']:.1f}",
        'RecipeServings': int(recipe['RecipeServings']),
        'HealthStatus': recipe['HealthStatus'],
        'Instructions': parse_list(recipe['RecipeInstructions']),
    }
    return render_home(prediction=session['prediction'], recipe_details=details, **context)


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
MEAL_SHARES = {'breakfast': 0.25, 'lunch': 0.40, 'dinner': 0.35}


def parse_diet_form(form):
    """Validate the form. Raises ValueError with a message for the user."""
    def number(name, label, low, high):
        try:
            value = float(form.get(name, ''))
        except ValueError:
            raise ValueError(f"{label} must be a number.") from None
        if not low <= value <= high:  # also rejects nan
            raise ValueError(f"{label} must be between {low} and {high}.")
        return value

    weight = number('weight', 'Current weight (kg)', 30, 300)
    height = number('height', 'Height (cm)', 120, 230)
    age = number('age', 'Age', 18, 100)
    goal_weight = number('goal_weight', 'Goal weight (kg)', 30, 300)
    sex = form.get('sex')
    if sex not in MIN_CALORIES:
        raise ValueError("Please select a gender.")
    activity = form.get('activity')
    if activity not in ACTIVITY_FACTORS:
        raise ValueError("Please select an activity level.")

    lowest_goal = MIN_HEALTHY_BMI * (height / 100) ** 2
    if goal_weight < weight and goal_weight < lowest_goal:
        raise ValueError(
            f"This goal is below the healthy range for your height (about {math.ceil(lowest_goal)} kg "
            "minimum). Please choose a higher goal or talk to a health professional."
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


@app.route('/diet', methods=['GET', 'POST'])
def diet():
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
        meal_type = 'Breakfast' if name == 'breakfast' else 'Dinner_Lunch'
        recipes = recommend_meals(meal_type, calories, exclude=used)
        used += [recipe['RecipeId'] for recipe in recipes]
        meals.append({'name': name.capitalize(), 'calories': calories, 'recipes': recipes})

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
