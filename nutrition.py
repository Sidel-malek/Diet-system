"""Calorie and macronutrient calculations, and meals that match them."""
import math

import search
from database import get_recipes

ACTIVITY_FACTORS = {
    'sedentary': 1.2,
    'light': 1.375,
    'moderate': 1.55,
    'active': 1.725,
}
MIN_CALORIES = {'male': 1500, 'female': 1200}
MIN_HEALTHY_BMI = 18.5
MEAL_SHARES = {'Petit-déjeuner': 0.25, 'Déjeuner': 0.40, 'Dîner': 0.35}


def parse_number(form, name, label, low, high):
    try:
        value = float(form.get(name, '').replace(',', '.'))
    except ValueError:
        raise ValueError(f"{label} : entrez un nombre.") from None
    if not low <= value <= high:  # also rejects nan
        raise ValueError(f"{label} : entrez une valeur entre {low} et {high}.")
    return value


def parse_weight(form):
    return parse_number(form, 'weight', 'Poids actuel (kg)', 30, 300)


def lowest_healthy_weight(height):
    return MIN_HEALTHY_BMI * (height / 100) ** 2


def parse_diet_form(form):
    """Validate the form. Raises ValueError with a message for the user."""
    weight = parse_weight(form)
    height = parse_number(form, 'height', 'Taille (cm)', 120, 230)
    age = parse_number(form, 'age', 'Âge', 18, 100)
    goal_weight = parse_number(form, 'goal_weight', 'Poids souhaité (kg)', 30, 300)
    sex = form.get('sex')
    if sex not in MIN_CALORIES:
        raise ValueError("Choisissez un sexe.")
    activity = form.get('activity')
    if activity not in ACTIVITY_FACTORS:
        raise ValueError("Choisissez un niveau d'activité.")

    lowest_goal = lowest_healthy_weight(height)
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
    # Within 1 kg of the goal: keep the weight stable
    if goal_weight < weight - 1:
        calories -= 500
    elif goal_weight > weight + 1:
        calories += 500
    minimum = MIN_CALORIES[sex]
    return max(calories, minimum), calories < minimum


def calculate_macronutrients(calories):
    """Grams of protein (15%), fat (25%) and carbohydrates (60%)."""
    return calories * 0.15 / 4, calories * 0.25 / 9, calories * 0.60 / 4


def meal_type(meal):
    return 'Breakfast' if meal == 'Petit-déjeuner' else 'Dinner_Lunch'


def closest_meal_ids(meal, calories, exclude=(), count=5):
    target = (calories, *calculate_macronutrients(calories))
    return search.closest_meals(meal_type(meal), target, exclude, count)


def recommend_meals(meal, calories, exclude=()):
    """Recipes whose calories and macros are closest to the target."""
    return get_recipes(closest_meal_ids(meal, calories, exclude))
