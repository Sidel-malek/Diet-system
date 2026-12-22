import ast
import html
import os
import re
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from dotenv import load_dotenv
from flask import Flask, redirect, render_template, request, session, url_for
from sklearn.feature_extraction.text import CountVectorizer

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / '.env')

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
# Data and models
# ---------------------------------------------------------------------------

# Nearest recipes by ingredients, and nearest recipes by content + nutrition
model_nn = joblib.load(BASE_DIR / 'models/nn_supervised_model_.pkl')
knn_similar = joblib.load(BASE_DIR / 'models/knn_unsupervised_model_.pkl')
preprocessor_similar = joblib.load(BASE_DIR / 'models/unsupervised_preprossesor_.pkl')

data = pd.read_csv(BASE_DIR / 'data/cleaned_recipes_.csv')
data_health = data[data['HealthStatus'] == 'Healthy']

# Must stay identical to the vectorizer model_nn was trained with.
vectorizer = CountVectorizer(tokenizer=lambda x: x.split(", "), token_pattern=None, lowercase=True)
vectorizer.fit(data['RecipeIngredientParts'])

MACRO_COLUMNS = ['Calories', 'ProteinContent', 'FatContent', 'CarbohydrateContent']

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
NOT_A_MEAL = ['Bar Cookie', 'Salad Dressings', 'Spaghetti Sauce',
              'Frozen Desserts', 'Desserts Fruit', 'Tarts']
# The dataset also contains recipes for animals
PET_FOOD = r"\b(?:dog|cat|pet|puppy|kitty) (?:food|treats?|biscuits?|cookies?)\b|\bfor (?:dogs|cats|pets)\b"


def build_meal_pool(meal_type):
    keep = (data['MealType'] == meal_type) & ~data['RecipeCategory'].isin(NOT_A_MEAL)
    keep &= ~data['Name'].str.contains(PET_FOOD, case=False, regex=True)
    for column, limit in MEAL_LIMITS.items():
        keep &= data[column] <= limit
    return data[keep]


MEAL_POOLS = {meal: build_meal_pool(meal) for meal in ('Breakfast', 'Dinner_Lunch')}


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
    recipes = data_health.sample(n=6).to_dict('records')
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
    positions = np.flatnonzero(data['RecipeId'] == recipe_id)
    if not len(positions):
        return "Recipe not found", 404
    selected = positions[0]

    features = preprocessor_similar.transform(data.iloc[[selected]])
    _, indices = knn_similar.kneighbors(features, n_neighbors=11)
    # The closest neighbour is normally the recipe itself: leave it out.
    similar = [i for i in indices[0] if i != selected][:10]

    return render_template(
        'recommendations.html',
        selected_recipe=data.iloc[selected].to_dict(),
        recommendations=data.iloc[similar].to_dict('records'),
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
    known = [item for item in items if item in vectorizer.vocabulary_]
    unknown = [item for item in items if item not in vectorizer.vocabulary_]
    return known, unknown


def estimate_health(known):
    """Share of healthy recipes among those with the most similar ingredients.

    This is an estimate: ingredients alone say nothing about quantities.
    """
    vector = vectorizer.transform([', '.join(known)])
    _, indices = model_nn.kneighbors(vector, n_neighbors=HEALTH_NEIGHBORS)
    share = float((data['HealthStatus'].iloc[indices[0]] == 'Healthy').mean())
    if share >= HEALTHY_FROM:
        label = 'Probably healthy'
    elif share <= UNHEALTHY_UP_TO:
        label = 'Probably unhealthy'
    else:
        label = 'Uncertain'
    return label, round(share * 100), [int(i) for i in indices[0][:6]]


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
    recipe = data.iloc[session['remaining_recipes'][0]]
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
            f"This goal is below the healthy range for your height (about {np.ceil(lowest_goal):.0f} kg "
            "minimum). Please choose a higher goal or talk to a health professional."
        )
    return weight, height, age, sex, activity, goal_weight


def calculate_daily_calories(weight, height, age, sex, activity, goal_weight):
    """Mifflin-St Jeor x activity, +/- 500 kcal, never below the minimum.

    Returns (calories, whether the minimum was applied).
    """
    bmr = 10 * weight + 6.25 * height - 5 * age + (5 if sex == 'male' else -161)
    calories = bmr * ACTIVITY_FACTORS[activity] + 500 * np.sign(goal_weight - weight)
    minimum = MIN_CALORIES[sex]
    return max(float(calories), minimum), bool(calories < minimum)


def calculate_macronutrients(calories):
    """Grams of protein (15%), fat (25%) and carbohydrates (60%)."""
    return calories * 0.15 / 4, calories * 0.25 / 9, calories * 0.60 / 4


def recommend_meals(meal_type, calories, exclude=(), count=5):
    """Recipes whose calories and macros are closest to the target, in proportion."""
    pool = MEAL_POOLS[meal_type]
    # Same order as MACRO_COLUMNS: calories, protein, fat, carbohydrates
    target = np.array([calories, *calculate_macronutrients(calories)])
    distances = (((pool[MACRO_COLUMNS].to_numpy() - target) / target) ** 2).sum(axis=1)
    distances[pool['RecipeId'].isin(exclude).to_numpy()] = np.inf
    return pool.iloc[np.argsort(distances)[:count]].to_dict('records')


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
