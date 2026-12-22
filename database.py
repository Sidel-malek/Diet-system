"""Connection to the recipe database (SQLite by default, or PostgreSQL)."""
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import Column, Float, Integer, MetaData, Table, Text, create_engine, select

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / '.env')


def database_url():
    url = os.environ.get('DATABASE_URL') or f"sqlite:///{(BASE_DIR / 'data/recipes.db').as_posix()}"
    # Hosting providers give postgres:// or postgresql://; SQLAlchemy needs the driver name.
    for prefix in ('postgres://', 'postgresql://'):
        if url.startswith(prefix):
            return 'postgresql+psycopg://' + url[len(prefix):]
    return url


engine = create_engine(database_url(), pool_pre_ping=True)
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
