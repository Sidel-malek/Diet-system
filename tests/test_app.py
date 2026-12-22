"""Run from the project folder, after python build_data.py:

    python -m unittest discover tests
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('SECRET_KEY', 'test-only')
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app as site  # noqa: E402
import build_data  # noqa: E402
import search  # noqa: E402
from database import get_recipes  # noqa: E402

PROFILE = dict(weight='80', height='175', age='30', sex='male', activity='light', goal_weight='70')


class SiteTest(unittest.TestCase):
    def setUp(self):
        self.client = site.app.test_client()

    def predict(self, ingredients):
        return self.client.post('/predict', data={'ingredients': ingredients})

    def diet(self, **changes):
        return self.client.post('/diet', data={**PROFILE, **changes})

    def test_predict_works_before_visiting_home(self):
        self.assertEqual(self.predict('chicken, rice').status_code, 200)

    def test_prediction_depends_on_ingredients(self):
        self.assertIn('Probably healthy', self.predict('lettuce, tomatoes, cucumber').text)
        self.assertIn('Probably unhealthy', self.predict('sugar, butter').text)

    def test_spacing_and_case_do_not_matter(self):
        self.assertEqual(site.split_ingredients('Chicken,rice ,\nBroccoli'),
                         (['chicken', 'rice', 'broccoli'], []))

    def test_unknown_ingredients_are_rejected(self):
        for text in ('zzzz', '', ' , '):
            self.assertEqual(self.predict(text).status_code, 400)

    def test_next_recipe(self):
        self.assertEqual(self.client.post('/next_recipe').status_code, 302)
        self.predict('chicken, rice')
        with self.client.session_transaction() as before:
            expected = before['remaining_recipes'][1]
        self.assertEqual(self.client.post('/next_recipe').status_code, 200)
        with self.client.session_transaction() as after:
            self.assertEqual(after['remaining_recipes'][0], expected)

    def test_recipe_is_not_recommended_to_itself(self):
        recipe = get_recipes(search.recipe_ids[:1])[0]
        page = self.client.get(f"/recommend/{recipe['RecipeId']}")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.text.count(f"<h3>{recipe['Name']}</h3>"), 1)
        self.assertEqual(page.text.count('class="recipe-card"'), 10)
        self.assertEqual(self.client.get('/recommend/99999999').status_code, 404)

    def test_calories(self):
        # BMR = 800 + 1093.75 - 150 + 5 = 1748.75
        calories, raised = site.calculate_daily_calories(80, 175, 30, 'male', 'sedentary', 70)
        self.assertAlmostEqual(calories, 1748.75 * 1.2 - 500)
        self.assertFalse(raised)
        self.assertEqual(site.calculate_daily_calories(45, 150, 60, 'female', 'sedentary', 43),
                         (1200, True))

    def test_meals_match_calories_and_macros(self):
        for calories in (300, 500, 800):
            target = (calories, *site.calculate_macronutrients(calories))
            for recipe in site.recommend_meals('Dinner_Lunch', calories):
                for column, wanted in zip(build_data.MACRO_COLUMNS, target):
                    self.assertLess(abs(recipe[column] - wanted) / wanted, 0.25, (calories, column))

    def test_no_pet_food_in_meals(self):
        row = dict.fromkeys(build_data.MEAL_LIMITS, 0)
        row.update(Name='Homemade Dog Food', RecipeCategory='Meat', MealType='Dinner_Lunch')
        self.assertEqual(build_data.meal_code(row), 0)
        self.assertEqual(build_data.meal_code({**row, 'Name': 'Chicago Hot Dog'}), 2)

    def test_diet_page(self):
        self.assertEqual(self.client.get('/diet').status_code, 200)
        page = self.diet()
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.text.count(' g of carbohydrates'), 15)

    def test_invalid_profiles_are_rejected(self):
        for change in (dict(weight='abc'), dict(weight='nan'), dict(weight='-5'), dict(height='1'),
                       dict(age='15'), dict(sex='x'), dict(activity=''), dict(goal_weight='50')):
            with self.subTest(change):
                self.assertEqual(self.diet(**change).status_code, 400)


if __name__ == '__main__':
    unittest.main()
