"""Databases: recipes and user accounts (SQLite files by default, or PostgreSQL).

Accounts have their own SQLite file, so rebuilding the recipes never touches them.
With PostgreSQL both live in the database given by DATABASE_URL.
"""
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import (Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, MetaData, String, Table,
                        Text, UniqueConstraint, create_engine, event, false,
                        inspect, select, text)

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / '.env')


def database_url(sqlite_file, *variables):
    url = next((os.environ[name] for name in variables if os.environ.get(name)),
               f"sqlite:///{(BASE_DIR / 'data' / sqlite_file).as_posix()}")
    # Hosting providers give postgres:// or postgresql://; SQLAlchemy needs the driver name.
    for prefix in ('postgres://', 'postgresql://'):
        if url.startswith(prefix):
            return 'postgresql+psycopg://' + url[len(prefix):]
    return url


engine = create_engine(database_url('recipes.db', 'DATABASE_URL'), pool_pre_ping=True)
metadata = MetaData()

TEXT_COLUMNS = ['Name', 'CookTime', 'RecipeCategory', 'RecipeIngredientQuantities',
                'RecipeIngredientParts', 'RecipeInstructions', 'HealthStatus', 'MealType']
NUMBER_COLUMNS = ['RecipeServings', 'AggregatedRating', 'Calories', 'FatContent',
                  'SaturatedFatContent', 'CholesterolContent', 'SodiumContent',
                  'CarbohydrateContent', 'FiberContent', 'SugarContent', 'ProteinContent']

recipes = Table(
    'recipes', metadata,
    Column('RecipeId', Integer, primary_key=True, autoincrement=False),
    *(Column(name, Text) for name in TEXT_COLUMNS),
    *(Column(name, Float) for name in NUMBER_COLUMNS),
)


def get_recipes(recipe_ids):
    """Recipes as dictionaries, in the order of recipe_ids."""
    recipe_ids = [int(recipe_id) for recipe_id in recipe_ids]
    with engine.connect() as connection:
        rows = connection.execute(select(recipes).where(recipes.c.RecipeId.in_(recipe_ids))).mappings()
        found = {row['RecipeId']: dict(row) for row in rows}
    return [found[recipe_id] for recipe_id in recipe_ids if recipe_id in found]


# ---------------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------------

users_engine = create_engine(
    database_url('users.db', 'USERS_DATABASE_URL', 'DATABASE_URL'), pool_pre_ping=True)
users_metadata = MetaData()

if users_engine.dialect.name == 'sqlite':
    @event.listens_for(users_engine, 'connect')
    def _enable_foreign_keys(connection, _record):
        connection.execute('PRAGMA foreign_keys = ON')
        connection.execute('PRAGMA journal_mode = WAL')  # reads continue during a write


def _owner():
    """Column linking a row to its user; the row is deleted with the account."""
    return Column('user_id', ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)


users = Table(
    'users', users_metadata,
    Column('id', Integer, primary_key=True),
    Column('email', String(254), nullable=False),
    Column('password_hash', String(255), nullable=False),
    Column('created_at', DateTime, nullable=False),
    Column('failed_logins', Integer, nullable=False, default=0),
    Column('locked_until', DateTime),
    # Profile, empty until the diet form is filled in
    Column('height', Float),
    Column('birth_year', Integer),
    Column('sex', String(10)),
    Column('activity', String(10)),
    Column('goal_weight', Float),
    Column('is_demo', Boolean, nullable=False, default=False, server_default=false()),
    UniqueConstraint('email', name='users_email_key'),
)
favorites = Table(
    'favorites', users_metadata, _owner(),
    Column('recipe_id', Integer, primary_key=True, autoincrement=False),
    Column('added_at', DateTime, nullable=False),
)
planned_meals = Table(
    'planned_meals', users_metadata, _owner(),
    Column('day', Date, primary_key=True),
    Column('meal', String(20), primary_key=True),
    Column('recipe_id', Integer, nullable=False),
)
bought_items = Table(
    'bought_items', users_metadata, _owner(),
    Column('week', Date, primary_key=True),
    Column('item', String(200), primary_key=True),
)
weights = Table(
    'weights', users_metadata, _owner(),
    Column('day', Date, primary_key=True),
    Column('kg', Float, nullable=False),
)
password_resets = Table(
    'password_resets', users_metadata, _owner(),
    Column('sent_at', DateTime, nullable=False),
)
users_metadata.create_all(users_engine)
if 'is_demo' not in {column['name'] for column in inspect(users_engine).get_columns('users')}:
    with users_engine.begin() as _connection:  # accounts created before the demo mode
        _connection.execute(text('ALTER TABLE users ADD COLUMN is_demo BOOLEAN NOT NULL DEFAULT FALSE'))
users_engine.dispose()  # gunicorn loads the site, then forks: no connection may be shared
