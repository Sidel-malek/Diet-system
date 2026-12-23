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
import french  # noqa: E402
import search  # noqa: E402
from database import get_recipes  # noqa: E402

PROFILE = dict(weight='80', height='175', age='30', sex='male', activity='light', goal_weight='70')


class SiteTest(unittest.TestCase):
    def setUp(self):
        self.client = site.app.test_client()

    def diet(self, **changes):
        return self.client.post('/programme', data={**PROFILE, **changes})

    def analyse(self, ingredients):
        return self.client.get('/analyse', query_string={'ingredients': ingredients}).text

    def search(self, *args, **filters):
        ids, total, unknown, page = search.find_recipes(*args, **filters)
        return get_recipes(ids), total, unknown, page

    def test_pages(self):
        for url in ('/', '/recettes', '/analyse', '/programme'):
            page = self.client.get(url)
            self.assertEqual(page.status_code, 200)
            self.assertIn('<html lang="fr">', page.text)
        self.assertEqual(self.client.get('/recettes/99999999').status_code, 404)
        self.assertIn('Page introuvable', self.client.get('/nimporte').text)

    def test_every_translation_can_be_searched(self):
        for typed in french.WORDS:
            _, total, unknown, _ = self.search(typed)
            self.assertEqual(unknown, [], typed)
            self.assertGreater(total, 0, typed)

    def test_search_in_french(self):
        recipes, total, unknown, _ = self.search('Poulet au citron')
        self.assertGreater(total, 1000)
        self.assertEqual(unknown, [])
        for recipe in recipes:
            text = f"{recipe['Name']} {recipe['RecipeIngredientParts']}".lower()
            self.assertIn('chicken', text)
            self.assertIn('lemon', text)
        self.assertEqual(self.search('pommes de terre')[1], self.search('potatoes')[1])
        self.assertEqual(self.search('soupe à l’oignon')[2], [])

    def test_unknown_words(self):
        self.assertEqual(self.search('xyzzy')[1:3], (0, ['xyzzy']))
        self.assertEqual(self.search('xyzzy poulet')[2], ['xyzzy'])
        self.assertIn('Aucune recette trouvée', self.client.get('/recettes?q=xyzzy').text)

    def test_filters(self):
        recipes, _, _, _ = self.search('poulet', meal='repas', max_calories=300, max_minutes=30, only_healthy=True)
        self.assertEqual(len(recipes), 24)
        for recipe in recipes:
            self.assertEqual(recipe['MealType'], 'Dinner_Lunch')
            self.assertLessEqual(recipe['Calories'], 300)
            self.assertLessEqual(french.minutes(recipe['CookTime']), 30)
            self.assertEqual(recipe['HealthStatus'], 'Healthy')

    def test_sort_and_pages(self):
        first, total, _, _ = self.search('poulet', sort='calories')
        second = self.search('poulet', sort='calories', page=2)[0]
        calories = [recipe['Calories'] for recipe in first + second]
        self.assertEqual(calories, sorted(calories))
        self.assertEqual(self.search('poulet', page=10 ** 9)[3], -(-total // 24))
        self.assertEqual(self.search('poulet', page=-5)[3], 1)

    def test_filters_are_kept_in_page_links(self):
        page = self.client.get('/recettes?q=poulet&calories=400&saine=1').text
        self.assertIn('/recettes?page=2&amp;q=poulet&amp;calories=400&amp;saine=1', page)

    def test_recipe_page(self):
        recipe_id = int(search.recipe_ids[0])
        page = self.client.get(f'/recettes/{recipe_id}').text
        self.assertIn('blueberries', page)
        self.assertIn('À limiter : riche en sucres<', page)
        self.assertEqual(page.count('class="card"'), 6)
        self.assertNotIn(recipe_id, search.similar_recipes(recipe_id))

    def test_analysis_depends_on_ingredients(self):
        self.assertIn('Plutôt sain<', self.analyse('laitue, tomates, concombre'))
        self.assertIn('Plutôt peu sain<', self.analyse('sucre, beurre'))

    def test_ingredients_in_french_or_english(self):
        known, unknown = site.split_ingredients('Œufs,riz ,\nBroccoli, huile d’olive, zzzz')
        self.assertEqual(list(known.values()), ['eggs', 'rice', 'broccoli', 'olive oil'])
        self.assertEqual(unknown, ['zzzz'])
        for name in french.GENERIC_INGREDIENTS.values():
            self.assertIn(name, search.vocabulary)
        self.assertIn('Aucun ingrédient reconnu', self.analyse('zzzz'))

    def test_typed_text_is_escaped(self):
        for url in ('/recettes?q=<script>x', '/analyse?ingredients=<script>x'):
            self.assertNotIn('<script>', self.client.get(url).text)

    def test_french_formats(self):
        self.assertEqual(french.minutes('1 hour, 5 minutes'), 65)
        self.assertIsNone(french.minutes('unknown'))
        self.assertEqual(french.duration('1 hour, 5 minutes'), '1\u00a0h 5\u00a0min')
        self.assertEqual(site.french_number(1234.56, 1), '1\u202f234,6')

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

    def test_no_pet_food(self):
        self.assertTrue(build_data.PET_FOOD.search('Homemade Dog Food'))
        self.assertFalse(build_data.PET_FOOD.search('Chicago Hot Dog'))
        for recipe in self.search('dog food')[0]:
            self.assertNotIn('dog food', recipe['Name'].lower())

    def test_diet_page(self):
        self.assertEqual(self.client.get('/programme').status_code, 200)
        page = self.diet()
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.text.count(' g de protéines</span>'), 15)

    def test_decimal_comma(self):
        self.assertEqual(self.diet(weight='80,5').status_code, 200)

    def test_invalid_profiles_are_rejected(self):
        for change in (dict(weight='abc'), dict(weight='nan'), dict(weight='-5'), dict(height='1'),
                       dict(age='15'), dict(sex='x'), dict(activity=''), dict(goal_weight='50')):
            with self.subTest(change):
                self.assertEqual(self.diet(**change).status_code, 400)


if __name__ == '__main__':
    unittest.main()
