"""Personal space: profile, favorites, weekly plan, shopping list and weight."""
import random
from datetime import date, datetime, timedelta

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError

import french
import search
from accounts import login_required, now
from database import (bought_items, favorites, get_recipes, planned_meals, users, users_engine,
                      weights)
from nutrition import (MEAL_SHARES, calculate_daily_calories, closest_meal_ids, lowest_healthy_weight,
                       parse_weight)

bp = Blueprint('space', __name__)

MEALS = {'matin': 'Petit-déjeuner', 'midi': 'Déjeuner', 'soir': 'Dîner'}
DAYS = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche']
MONTHS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre',
          'octobre', 'novembre', 'décembre']


@bp.app_template_filter('jour')
def french_day(day):
    return f"{DAYS[day.weekday()]} {french_date(day, year=False)}"


@bp.app_template_filter('date')
def french_date(day, year=True):
    text = f"{'1er' if day.day == 1 else day.day} {MONTHS[day.month - 1]}"
    return f"{text} {day.year}" if year else text


def rows(query):
    with users_engine.connect() as connection:
        return connection.execute(query).mappings().all()


def replace_row(table, key, **values):
    """Insert a row of the current user, replacing the one with the same key."""
    with users_engine.begin() as connection:
        connection.execute(delete(table).where(*own(table, **key)))
        connection.execute(insert(table).values(user_id=g.user['id'], **key, **values))


def own(table, **key):
    return [table.c.user_id == g.user['id'], *(table.c[name] == value for name, value in key.items())]


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------

def weight_history():
    return rows(select(weights).where(*own(weights)).order_by(weights.c.day))


def saved_profile():
    """Values for the diet form."""
    history = weight_history()
    if g.user['height'] is None or not history:
        return {}
    return {
        'weight': f"{history[-1]['kg']:g}", 'height': f"{g.user['height']:g}",
        'age': date.today().year - g.user['birth_year'], 'sex': g.user['sex'],
        'activity': g.user['activity'], 'goal_weight': f"{g.user['goal_weight']:g}",
    }


def save_profile(weight, height, age, sex, activity, goal_weight):
    with users_engine.begin() as connection:
        connection.execute(update(users).where(users.c.id == g.user['id']).values(
            height=height, birth_year=date.today().year - int(age), sex=sex, activity=activity,
            goal_weight=goal_weight))
    replace_row(weights, {'day': date.today()}, kg=weight)


def daily_target():
    """Calories per day for the saved profile and the latest weight, or None."""
    history = weight_history()
    if g.user['height'] is None or not history:
        return None
    weight = history[-1]['kg']
    goal = g.user['goal_weight']
    if goal < weight:  # never aim below a healthy weight, even after the weight has changed
        goal = max(goal, lowest_healthy_weight(g.user['height']))
    age = date.today().year - g.user['birth_year']
    return calculate_daily_calories(
        weight, g.user['height'], age, g.user['sex'], g.user['activity'], goal)[0]


@bp.route('/mon-espace')
@login_required
def home():
    monday = monday_of(date.today())
    today = [entry for entry in week_entries(monday) if entry['day'] == date.today()]
    recipes = recipes_by_id(entry['recipe_id'] for entry in today)
    history = weight_history()
    return render_template(
        'space.html', target=daily_target(), latest=history[-1] if history else None,
        today={entry['meal']: recipes.get(entry['recipe_id']) for entry in today}, meals=MEALS,
        favorite_count=rows(select(func.count().label('n')).where(*own(favorites)))[0]['n'])


# ---------------------------------------------------------------------------
# Favorites
# ---------------------------------------------------------------------------

def recipe_context(recipe_id):
    """What the recipe page needs for a logged-in user."""
    if g.user is None:
        return {}
    return {
        'is_favorite': bool(rows(select(favorites).where(*own(favorites, recipe_id=recipe_id)))),
        'plan_days': [date.today() + timedelta(days=n) for n in range(14)],
        'meals': MEALS,
    }


def existing_recipe(recipe_id):
    if not search.exists(recipe_id):
        abort(404)
    return recipe_id


@bp.route('/favoris')
@login_required
def favorite_list():
    saved = rows(select(favorites).where(*own(favorites)).order_by(favorites.c.added_at.desc()))
    return render_template('favorites.html', recipes=get_recipes(row['recipe_id'] for row in saved))


@bp.route('/favoris/<int:recipe_id>', methods=['POST'])
@login_required
def set_favorite(recipe_id):
    if request.form.get('action') == 'retirer':
        with users_engine.begin() as connection:
            connection.execute(delete(favorites).where(*own(favorites, recipe_id=recipe_id)))
        flash("Recette retirée des favoris.")
    else:
        replace_row(favorites, {'recipe_id': existing_recipe(recipe_id)}, added_at=now())
        flash("Recette ajoutée aux favoris.")
    return redirect(url_for('recipe_page', recipe_id=recipe_id))


# ---------------------------------------------------------------------------
# Weekly plan
# ---------------------------------------------------------------------------

def parse_day(text):
    """Day given in a form or an address, limited to a year around today."""
    try:
        day = datetime.strptime(text or '', '%Y-%m-%d').date()
    except ValueError:
        abort(400, "Cette date n'est pas valide.")
    if abs((day - date.today()).days) > 366:
        abort(400, "Cette date est trop éloignée.")
    return day


def monday_of(day):
    return day - timedelta(days=day.weekday())


def asked_week():
    text = request.values.get('semaine')
    return monday_of(parse_day(text) if text else date.today())


def week_entries(monday):
    return rows(select(planned_meals).where(
        *own(planned_meals), planned_meals.c.day.between(monday, monday + timedelta(days=6))))


def recipes_by_id(recipe_ids):
    return {recipe['RecipeId']: recipe for recipe in get_recipes(set(recipe_ids))}


@bp.route('/semaine')
@login_required
def week():
    monday = asked_week()
    entries = week_entries(monday)
    recipes = recipes_by_id(entry['recipe_id'] for entry in entries)
    planned = {(entry['day'], entry['meal']): recipes.get(entry['recipe_id']) for entry in entries}
    days = []
    for offset in range(7):
        day = monday + timedelta(days=offset)
        slots = {meal: planned.get((day, meal)) for meal in MEALS}
        days.append({'day': day, 'slots': slots,
                     'calories': sum(recipe['Calories'] for recipe in slots.values() if recipe)})
    return render_template(
        'week.html', monday=monday, previous=monday - timedelta(days=7), following=monday + timedelta(days=7),
        days=days, meals=MEALS, target=daily_target(), today=date.today(),
        can_fill=any(entry['day'] >= date.today() and not all(entry['slots'].values()) for entry in days))


def back_to_week(day):
    return redirect(url_for('space.week', semaine=monday_of(day), _anchor=f'j{day}'))


def pick_meal(meal, target, exclude):
    """A varied choice among the recipes closest to the target."""
    name = MEALS[meal]
    return int(random.choice(closest_meal_ids(name, target * MEAL_SHARES[name], exclude, 25)))


def plan_empty_meals(monday, target, first_day):
    """Suggest a recipe for every empty meal of the week, from first_day on."""
    entries = week_entries(monday)
    taken = {(entry['day'], entry['meal']) for entry in entries}
    used = [entry['recipe_id'] for entry in entries]
    new_meals = []
    for offset in range(7):
        day = monday + timedelta(days=offset)
        for meal in MEALS:
            if day >= first_day and (day, meal) not in taken:
                recipe_id = pick_meal(meal, target, used)
                used.append(recipe_id)
                new_meals.append({'user_id': g.user['id'], 'day': day, 'meal': meal, 'recipe_id': recipe_id})
    if new_meals:
        try:
            with users_engine.begin() as connection:
                connection.execute(insert(planned_meals), new_meals)
        except IntegrityError:
            pass  # button pressed twice: the first request already filled the week


@bp.route('/semaine/remplir', methods=['POST'])
@login_required
def fill_week():
    monday = asked_week()
    target = daily_target()
    if target is None:
        flash("Remplissez d'abord votre profil : il sert à choisir les repas.")
        return redirect(url_for('diet_plan'))
    plan_empty_meals(monday, target, date.today())
    return redirect(url_for('space.week', semaine=monday))


@bp.route('/semaine/repas', methods=['POST'])
@login_required
def set_meal():
    """Add, change or remove one meal."""
    day = parse_day(request.form.get('day'))
    meal = request.form.get('meal')
    if meal not in MEALS:
        abort(400, "Ce repas n'est pas valide.")
    key = {'day': day, 'meal': meal}
    action = request.form.get('action')
    if action == 'retirer':
        with users_engine.begin() as connection:
            connection.execute(delete(planned_meals).where(*own(planned_meals, **key)))
    elif action == 'autre':
        target = daily_target()
        if target is None:
            flash("Remplissez d'abord votre profil : il sert à choisir les repas.")
            return redirect(url_for('diet_plan'))
        used = [entry['recipe_id'] for entry in week_entries(monday_of(day))]
        replace_row(planned_meals, key, recipe_id=pick_meal(meal, target, used))
    else:
        recipe_id = existing_recipe(request.form.get('recipe_id', type=int))
        replace_row(planned_meals, key, recipe_id=recipe_id)
        flash(f"Recette ajoutée : {french_day(day)}, {MEALS[meal].lower()}.")
    return back_to_week(day)


# ---------------------------------------------------------------------------
# Shopping list
# ---------------------------------------------------------------------------

def week_ingredients(monday):
    """{ingredient: recipes that use it} for the week, in alphabetical order."""
    entries = week_entries(monday)
    recipes = recipes_by_id(entry['recipe_id'] for entry in entries)
    items = {}
    for recipe in recipes.values():
        for name in dict.fromkeys(recipe['RecipeIngredientParts'].split(', ')):
            if 'character(0' in name or not name.strip():
                continue
            item = french.ingredient(name)[:200]
            if item not in french.NOT_BOUGHT and recipe not in items.setdefault(item, []):
                items[item].append(recipe)
    return dict(sorted(items.items(), key=lambda pair: french.plain(pair[0])))


@bp.route('/courses', methods=['GET', 'POST'])
@login_required
def shopping():
    monday = asked_week()
    items = week_ingredients(monday)
    if request.method == 'POST':
        checked = [item for item in dict.fromkeys(request.form.getlist('item')) if item in items]
        with users_engine.begin() as connection:
            connection.execute(delete(bought_items).where(*own(bought_items, week=monday)))
            if checked:
                connection.execute(insert(bought_items), [
                    {'user_id': g.user['id'], 'week': monday, 'item': item} for item in checked])
        return redirect(url_for('space.shopping', semaine=monday))
    bought = {row['item'] for row in rows(select(bought_items).where(*own(bought_items, week=monday)))}
    return render_template('shopping.html', monday=monday, items=items, bought=bought)


# ---------------------------------------------------------------------------
# Weight
# ---------------------------------------------------------------------------

CHART = {'width': 440, 'height': 230, 'left': 38, 'right': 60, 'top': 16, 'bottom': 30}


def weight_chart(history, goal):
    """Positions for the SVG line chart, or None with fewer than two weights."""
    if len(history) < 2:
        return None
    values = [row['kg'] for row in history] + ([goal] if goal else [])
    low, high = min(values), max(values)
    step = next((size for size in (1, 2, 5, 10, 20, 50) if (high - low) / size <= 4), 100)
    low, high = (low // step) * step, (high // step + 1) * step
    first, last = history[0]['day'], history[-1]['day']
    plot_width = CHART['width'] - CHART['left'] - CHART['right']
    plot_height = CHART['height'] - CHART['top'] - CHART['bottom']

    def x(day):
        return round(CHART['left'] + plot_width * (day - first).days / (last - first).days, 1)

    def y(kg):
        return round(CHART['top'] + plot_height * (high - kg) / (high - low), 1)

    return {
        **CHART, 'first': first, 'last': last,
        'points': [{'x': x(row['day']), 'y': y(row['kg']), **row} for row in history],
        'ticks': [{'y': y(low + n * step), 'kg': low + n * step}
                  for n in range(int(round((high - low) / step)) + 1)],
        'goal_y': y(goal) if goal else None,
    }


@bp.route('/poids', methods=['GET', 'POST'])
@login_required
def weight():
    error = None
    if request.method == 'POST':
        day = parse_day(request.form.get('day'))
        if request.form.get('action') == 'retirer':
            with users_engine.begin() as connection:
                connection.execute(delete(weights).where(*own(weights, day=day)))
            return redirect(url_for('space.weight'))
        try:
            if day > date.today():
                raise ValueError("La date ne peut pas être dans le futur.")
            replace_row(weights, {'day': day}, kg=parse_weight(request.form))
            return redirect(url_for('space.weight'))
        except ValueError as problem:
            error = str(problem)
    history = weight_history()
    return render_template('weight.html', history=history, goal=g.user['goal_weight'], error=error,
                           chart=weight_chart(history, g.user['goal_weight']),
                           today=date.today()), 400 if error else 200
