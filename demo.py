"""Demo mode, for a portfolio: temporary spaces filled with made-up data, no sign-up."""
import os
import random
import secrets
from datetime import date, timedelta

from flask import Blueprint, abort, g, redirect, render_template, request
from sqlalchemy import delete, insert, select

import search
import space
from accounts import demo_mode, next_page, now, start_session
from database import bought_items, favorites, users, users_engine, weights

bp = Blueprint('demo', __name__)

LIFETIME = timedelta(hours=24)
MAX_SPACES = 300  # the oldest are deleted beyond this number
PROFILE = {'height': 170, 'birth_year': date.today().year - 32, 'sex': 'female',
           'activity': 'light', 'goal_weight': 65}
# Days ago -> weight
WEIGHTS = {70: 73.1, 63: 72.6, 56: 72.8, 49: 71.9, 41: 71.5, 35: 71.6, 28: 70.7, 20: 70.2,
           13: 70.4, 6: 69.7, 0: 69.4}


@bp.app_context_processor
def settings():
    return {'demo': demo_mode(), 'github_url': os.environ.get('GITHUB_URL')}


def delete_old_spaces():
    with users_engine.begin() as connection:
        connection.execute(delete(users).where(users.c.is_demo, users.c.created_at < now() - LIFETIME))
        kept = select(users.c.id).where(users.c.is_demo).order_by(users.c.id.desc()).limit(MAX_SPACES - 1)
        recent = [row.id for row in connection.execute(kept)]
        connection.execute(delete(users).where(users.c.is_demo, users.c.id.not_in(recent)))


def create_space():
    """A new user with a profile, weights, favorites, a full week and a started shopping list."""
    name = secrets.token_hex(12)
    with users_engine.begin() as connection:
        connection.execute(insert(users).values(
            email=f'{name}@demo.invalid', password_hash=secrets.token_hex(32),  # nobody can log in with it
            created_at=now(), is_demo=True, **PROFILE))
        user = connection.execute(
            select(users).where(users.c.email == f'{name}@demo.invalid')).mappings().one()
        connection.execute(insert(weights), [
            {'user_id': user['id'], 'day': date.today() - timedelta(days=days), 'kg': kg}
            for days, kg in WEIGHTS.items()])
        recipe_ids = search.find_recipes('poulet citron', only_healthy=True, per_page=4)[0]
        connection.execute(insert(favorites), [
            {'user_id': user['id'], 'recipe_id': int(recipe_id), 'added_at': now()} for recipe_id in recipe_ids])

    g.user = user
    monday = space.monday_of(date.today())
    space.plan_empty_meals(monday, space.daily_target(), monday)
    items = list(space.week_ingredients(monday))
    with users_engine.begin() as connection:
        connection.execute(insert(bought_items), [
            {'user_id': user['id'], 'week': monday, 'item': item}
            for item in random.sample(items, min(4, len(items)))])
    return user


@bp.route('/demo', methods=['GET', 'POST'])
def start():
    if not demo_mode():
        abort(404)
    if g.user:
        return redirect(next_page())
    if request.method == 'GET':
        return render_template('demo.html')
    delete_old_spaces()
    start_session(create_space())
    return redirect(next_page())
