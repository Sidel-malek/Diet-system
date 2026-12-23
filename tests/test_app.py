"""Run from the project folder, after python build_data.py:

    python -m unittest discover tests
"""
import atexit
import hashlib
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

os.environ.setdefault('SECRET_KEY', 'test-only')
os.environ['SMTP_HOST'] = ''  # never send real e-mails
os.environ['DEMO_MODE'] = ''
# Never touch the real accounts: TEST_USERS_DATABASE_URL, or a temporary file
_folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ['USERS_DATABASE_URL'] = (
    os.environ.get('TEST_USERS_DATABASE_URL') or f"sqlite:///{Path(_folder.name, 'users.db').as_posix()}")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import accounts  # noqa: E402
import app as site  # noqa: E402
import build_data  # noqa: E402
import demo  # noqa: E402
import french  # noqa: E402
import search  # noqa: E402
import nutrition  # noqa: E402
import space  # noqa: E402
from database import get_recipes, users, users_engine, users_metadata  # noqa: E402

atexit.register(users_engine.dispose)
accounts.HASH_METHOD = 'pbkdf2:sha256:1000'  # the real one is slow on purpose

PROFILE = dict(weight='80', height='175', age='30', sex='male', activity='light', goal_weight='70')



class Client:
    """Test client that fills in the form token like a browser."""

    def __init__(self):
        self.http = site.app.test_client()
        self.get = self.http.get

    def token(self):
        page = self.http.get('/programme').text
        return re.search(r'name="csrf" value="(\w+)"', page)[1]

    def post(self, url, data=None, **options):
        return self.http.post(url, data={'csrf': self.token(), **(data or {})}, **options)


class SiteTest(unittest.TestCase):
    def setUp(self):
        self.client = Client()

    def diet(self, **changes):
        return self.client.post('/programme', data={**PROFILE, **changes})

    def analyse(self, ingredients):
        return self.client.get('/analyse', query_string={'ingredients': ingredients}).text

    def search(self, *args, **filters):
        ids, total, unknown, page = search.find_recipes(*args, **filters)
        return get_recipes(ids), total, unknown, page

    def test_health(self):
        self.assertEqual(self.client.get('/sante').text, 'ok')

    def test_pages(self):
        for url in ('/', '/recettes', '/analyse', '/programme', '/a-propos'):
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
        calories, raised = nutrition.calculate_daily_calories(80, 175, 30, 'male', 'sedentary', 70)
        self.assertAlmostEqual(calories, 1748.75 * 1.2 - 500)
        self.assertFalse(raised)
        self.assertEqual(nutrition.calculate_daily_calories(45, 150, 60, 'female', 'sedentary', 43),
                         (1200, True))

    def test_meals_match_calories_and_macros(self):
        for calories in (300, 500, 800):
            target = (calories, *nutrition.calculate_macronutrients(calories))
            for recipe in nutrition.recommend_meals('Déjeuner', calories):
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


PASSWORD = 'un bon mot de passe'
WEEK = [date.today() - timedelta(days=date.today().weekday()) + timedelta(days=n) for n in range(7)]


class AccountTest(unittest.TestCase):
    def setUp(self):
        self.client = self.new_user('lea@example.com')

    def tearDown(self):
        with users_engine.begin() as connection:
            connection.execute(users.delete())

    def new_user(self, email):
        client = Client()
        response = client.post('/inscription', {'email': email, 'password': PASSWORD, 'consent': '1'})
        self.assertEqual(response.status_code, 302)
        return client

    def count(self, table):
        with users_engine.connect() as connection:
            return len(connection.execute(users_metadata.tables[table].select()).all())

    def logged_in(self, client):
        return client.get('/mon-espace').status_code == 200

    def log_in(self, email, password, **extra):
        client = Client()
        return client, client.post('/connexion', {'email': email, 'password': password, **extra})

    # Accounts

    def test_private_pages_need_an_account(self):
        for url in ('/mon-espace', '/semaine', '/courses', '/favoris', '/poids', '/compte', '/compte/donnees'):
            response = Client().get(url)
            self.assertEqual(response.status_code, 302, url)
            self.assertIn('/connexion', response.location)
            page = self.client.get(url)
            self.assertEqual(page.status_code, 200, url)
            self.assertEqual(page.headers['Cache-Control'], 'private, no-store')

    def test_signup_is_checked(self):
        good = {'email': 'new@example.com', 'password': PASSWORD, 'consent': '1'}
        for change in ({'email': 'pasunemail'}, {'password': 'court'}, {'consent': ''},
                       {'email': 'LEA@example.com '}):
            self.assertEqual(Client().post('/inscription', {**good, **change}).status_code, 400, change)
        self.assertEqual(self.count('users'), 1)

    def test_password_is_hashed(self):
        with users_engine.connect() as connection:
            self.assertNotIn(PASSWORD, connection.execute(users.select()).mappings().one()['password_hash'])

    def test_login_and_logout(self):
        self.assertEqual(self.log_in('lea@example.com', 'mauvais')[1].status_code, 401)
        self.assertEqual(self.log_in('inconnu@example.com', PASSWORD)[1].status_code, 401)
        client, response = self.log_in(' Lea@Example.com', PASSWORD)
        self.assertEqual(response.location, '/mon-espace')
        self.assertTrue(self.logged_in(client))
        client.post('/deconnexion')
        self.assertFalse(self.logged_in(client))

    def test_login_only_returns_to_this_site(self):
        for target, expected in (('/recettes/38', '/recettes/38'), ('//evil.test', '/mon-espace'),
                                 ('https://evil.test', '/mon-espace'), ('/\\evil.test', '/mon-espace'),
                                 ('/\t/evil.test', '/mon-espace')):
            self.assertEqual(self.log_in('lea@example.com', PASSWORD, suite=target)[1].location, expected)

    def test_too_many_logins_lock_the_account(self):
        for _ in range(10):
            self.assertEqual(self.log_in('lea@example.com', 'mauvais')[1].status_code, 401)
        self.assertEqual(self.log_in('lea@example.com', PASSWORD)[1].status_code, 429)

    def test_forms_need_the_token(self):
        for url in ('/favoris/38', '/compte/supprimer', '/connexion', '/programme', '/deconnexion'):
            self.assertEqual(self.client.http.post(url, data={'password': PASSWORD}).status_code, 400)
        self.assertTrue(self.logged_in(self.client))

    def test_changing_password_logs_other_sessions_out(self):
        other, _ = self.log_in('lea@example.com', PASSWORD)
        url = '/compte/mot-de-passe'
        new = 'un autre mot de passe'
        self.assertEqual(self.client.post(url, {'password': 'faux', 'new_password': new}).status_code, 400)
        self.assertEqual(self.client.post(url, {'password': PASSWORD, 'new_password': 'x'}).status_code, 400)
        self.assertEqual(self.client.post(url, {'password': PASSWORD, 'new_password': new}).status_code, 302)
        self.assertTrue(self.logged_in(self.client))
        self.assertFalse(self.logged_in(other))
        self.assertEqual(self.log_in('lea@example.com', new)[1].status_code, 302)

    def test_forgotten_password(self):
        settings = {'SMTP_HOST': 'smtp.test', 'MAIL_FROM': 'foody@example.com', 'SITE_URL': 'https://foody.test/'}
        self.assertNotIn('oublié', Client().get('/connexion').text)
        self.assertEqual(Client().get('/mot-de-passe-oublie').status_code, 404)
        sent = []
        with (mock.patch.dict(os.environ, settings), mock.patch('mail.send', lambda *mail: sent.append(mail)),
              mock.patch('threading.Thread', lambda target: mock.Mock(start=target))):
            self.assertIn('oublié', Client().get('/connexion').text)
            answers = [Client().post('/mot-de-passe-oublie', {'email': email})
                       for email in ('inconnu@example.com', 'Lea@example.com', 'lea@example.com')]
        self.assertEqual([answer.status_code for answer in answers], [200] * 3)
        self.assertEqual(len({answer.text for answer in answers}), 1)
        self.assertEqual(len(sent), 1)  # the second request came too early
        self.assertEqual(sent[0][0], 'lea@example.com')
        path = re.search(r'https://foody\.test(/nouveau-mot-de-passe/\S+)', sent[0][2])[1]

        new = 'un autre mot de passe'
        visitor = Client()
        self.assertEqual(visitor.get(path).status_code, 200)
        self.assertEqual(visitor.get(path + 'x').status_code, 400)
        self.assertEqual(visitor.post(path, {'password': 'court'}).status_code, 400)
        self.assertEqual(visitor.post(path, {'password': new}).status_code, 302)
        self.assertTrue(self.logged_in(visitor))
        self.assertFalse(self.logged_in(self.client))
        self.assertEqual(Client().get(path).status_code, 400)  # only works once
        self.assertEqual(self.log_in('lea@example.com', new)[1].status_code, 302)

    def test_reset_link_expires(self):
        with users_engine.connect() as connection:
            user = connection.execute(users.select()).mappings().one()
        with site.app.app_context():
            token = accounts.reset_token(user)
            self.assertIsNotNone(accounts.user_from_token(token))
            with mock.patch('time.time', return_value=time.time() + 3700):
                self.assertIsNone(accounts.user_from_token(token))

    def test_export_and_deletion(self):
        self.client.post('/programme', PROFILE)
        self.client.post('/favoris/38')
        self.client.post('/semaine/remplir', {'semaine': WEEK[0] + timedelta(days=7)})
        data = self.client.get('/compte/donnees').json
        self.assertEqual(data['users'][0]['email'], 'lea@example.com')
        self.assertNotIn('password_hash', data['users'][0])
        self.assertEqual(data['favorites'][0]['recipe_id'], 38)
        self.assertEqual(self.client.post('/compte/supprimer', {'password': 'faux'}).status_code, 400)
        self.client.post('/compte/supprimer', {'password': PASSWORD})
        for table in users_metadata.tables:
            self.assertEqual(self.count(table), 0, table)
        self.assertFalse(self.logged_in(self.client))

    def test_users_only_see_their_own_data(self):
        self.client.post('/programme', PROFILE)
        self.client.post('/favoris/38')
        self.client.post('/semaine/repas', {'day': WEEK[0], 'meal': 'midi', 'recipe_id': 38})
        other = self.new_user('tom@example.com')
        for url in ('/favoris', '/semaine', '/courses', '/poids', '/compte/donnees'):
            page = other.get(url).text
            self.assertNotIn('Berry Blue', page)
            self.assertNotIn('lea@example.com', page)
        other.post('/favoris/38', {'action': 'retirer'})
        other.post('/semaine/repas', {'day': WEEK[0], 'meal': 'midi', 'action': 'retirer'})
        other.post('/poids', {'day': date.today(), 'action': 'retirer'})
        self.assertEqual([self.count(name) for name in ('favorites', 'planned_meals', 'weights')], [1, 1, 1])

    # Building the data without Git LFS

    def test_interrupted_download_continues(self):
        content = os.urandom(300_000)
        starts = []

        class Server(BaseHTTPRequestHandler):
            def do_GET(self):
                start = int(self.headers.get('Range', 'bytes=0-')[6:-1])
                starts.append(start)
                self.send_response(206 if start else 200)
                self.send_header('Content-Length', str(len(content) - start))
                self.end_headers()
                self.wfile.write(content[start:start + 120_000])  # then the connection breaks

            def log_message(self, *args):
                pass

        server = HTTPServer(('127.0.0.1', 0), Server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with tempfile.TemporaryDirectory() as folder, mock.patch('time.sleep'), mock.patch('builtins.print'):
            csv_path = Path(folder) / 'recipes.csv'
            url = f'http://127.0.0.1:{server.server_port}/'
            for digest, works in ((hashlib.sha256(content).hexdigest(), True), ('0' * 64, False)):
                csv_path.write_text(f'version https://git-lfs.github.com/spec/v1\noid sha256:{digest}\nsize 1\n')
                with mock.patch.object(build_data, 'CSV_PATH', csv_path), mock.patch.dict(os.environ, CSV_URL=url):
                    if works:
                        build_data.download_csv()
                        self.assertEqual(csv_path.read_bytes(), content)
                    else:
                        self.assertRaises(RuntimeError, build_data.download_csv)
        self.assertEqual(starts[:3], [0, 120_000, 240_000])

    # Demo mode

    def test_demo(self):
        self.assertEqual(Client().get('/demo').status_code, 404)
        with mock.patch.dict(os.environ, {'DEMO_MODE': '1'}):
            visitor = Client()
            for url in ('/inscription', '/connexion', '/mot-de-passe-oublie', '/mon-espace'):
                self.assertTrue(visitor.get(url).location.startswith('/demo'), url)
            self.assertIn('Essayer la démo', visitor.get('/').text)
            self.assertEqual(visitor.post('/demo', {'suite': '/semaine'}).location, '/semaine')
            for url in ('/mon-espace', '/semaine', '/courses', '/favoris', '/poids', '/compte', '/programme'):
                page = visitor.get(url)
                self.assertEqual(page.status_code, 200, url)
                self.assertNotIn('demo.invalid', page.text)
                self.assertIn('Projet de démonstration', page.text)
            data = visitor.get('/compte/donnees').json
            self.assertEqual([len(data[name]) for name in ('planned_meals', 'favorites', 'weights')], [21, 4, 11])
            Client().post('/demo')
            self.assertEqual(self.count('users'), 3)
            visitor.post('/compte/supprimer')
            self.assertEqual(self.count('users'), 2)
            self.assertFalse(self.logged_in(visitor))

    def test_old_demo_spaces_are_deleted_but_not_accounts(self):
        with mock.patch.dict(os.environ, {'DEMO_MODE': '1'}):
            Client().post('/demo')
            with users_engine.begin() as connection:
                connection.execute(users.update().values(created_at=accounts.now() - timedelta(days=2)))
            Client().post('/demo')
            self.assertEqual(self.count('users'), 2)  # the real account and the new space
            with mock.patch.object(demo, 'MAX_SPACES', 2):
                for _ in range(3):
                    Client().post('/demo')
            self.assertEqual(self.count('users'), 3)
        self.assertTrue(self.logged_in(self.client))

    # Personal space

    def test_favorites(self):
        self.client.post('/favoris/38')
        self.client.post('/favoris/38')
        self.assertIn('Berry Blue', self.client.get('/favoris').text)
        self.assertIn('Retirer des favoris', self.client.get('/recettes/38').text)
        self.client.post('/favoris/38', {'action': 'retirer'})
        self.assertNotIn('Berry Blue', self.client.get('/favoris').text)
        self.assertEqual(self.client.post('/favoris/99999999').status_code, 404)

    def test_profile_is_saved(self):
        self.assertIn('Remplir mon profil', self.client.get('/mon-espace').text)
        self.client.post('/programme', PROFILE)
        page = self.client.get('/programme').text
        self.assertIn('value="175"', page)
        self.assertIn('value="male" selected', page)
        # (800 + 1093.75 - 150 + 5) x 1.375 - 500
        self.assertIn('1\u202f905 kcal', self.client.get('/mon-espace').text)
        self.client.post('/poids', {'day': date.today(), 'weight': '78'})
        self.assertIn('1\u202f877 kcal', self.client.get('/mon-espace').text)

    def test_visitors_are_not_saved(self):
        Client().post('/programme', PROFILE)
        self.assertEqual(self.count('weights'), 0)

    def test_fill_week(self):
        week = WEEK[0] + timedelta(days=7)
        self.assertEqual(self.client.post('/semaine/remplir', {'semaine': week}).location, '/programme')
        self.client.post('/programme', PROFILE)
        self.client.post('/semaine/repas', {'day': week, 'meal': 'midi', 'recipe_id': 38})
        self.client.post('/semaine/remplir', {'semaine': week})
        meals = self.client.get('/compte/donnees').json['planned_meals']
        self.assertEqual(len(meals), 21)
        self.assertEqual(len({meal['recipe_id'] for meal in meals}), 21)
        self.assertIn(38, [meal['recipe_id'] for meal in meals])
        target = 1748.75 * 1.375 - 500
        for day in (week + timedelta(days=n) for n in range(1, 7)):
            recipes = get_recipes(meal['recipe_id'] for meal in meals if meal['day'] == str(day))
            self.assertLess(abs(sum(recipe['Calories'] for recipe in recipes) - target), target * 0.15)

    def test_past_days_are_not_filled(self):
        self.client.post('/programme', PROFILE)
        self.client.post('/semaine/remplir', {'semaine': WEEK[0]})
        days = {meal['day'] for meal in self.client.get('/compte/donnees').json['planned_meals']}
        self.assertEqual(min(days), str(date.today()))
        self.assertNotIn('Remplir les repas vides', self.client.get('/semaine').text)

    def test_change_and_remove_a_meal(self):
        self.client.post('/programme', PROFILE)
        slot = {'day': WEEK[2], 'meal': 'soir'}
        self.client.post('/semaine/repas', {**slot, 'recipe_id': 38})
        self.assertIn('Berry Blue', self.client.get('/semaine').text)
        self.client.post('/semaine/repas', {**slot, 'action': 'autre'})
        self.assertNotIn('Berry Blue', self.client.get('/semaine').text)
        self.assertEqual(self.count('planned_meals'), 1)
        self.client.post('/semaine/repas', {**slot, 'action': 'retirer'})
        self.assertEqual(self.count('planned_meals'), 0)

    def test_wrong_plan_values(self):
        slot = {'day': WEEK[0], 'meal': 'midi', 'recipe_id': 38}
        for change, status in (({'day': 'x'}, 400), ({'day': '1990-01-01'}, 400), ({'meal': 'x'}, 400),
                               ({'recipe_id': 99999999}, 404), ({'recipe_id': 'x'}, 404)):
            self.assertEqual(self.client.post('/semaine/repas', {**slot, **change}).status_code, status)
        self.assertEqual(self.client.get('/semaine?semaine=x').status_code, 400)

    def test_shopping_list(self):
        self.client.post('/semaine/repas', {'day': WEEK[0], 'meal': 'midi', 'recipe_id': 38})
        page = self.client.get('/courses').text
        for item in ('myrtilles', 'sucre', 'jus de citron'):
            self.assertIn(f'value="{item}"', page)
        self.client.post('/courses', {'item': ['sucre', 'intrus']})
        self.assertIn('value="sucre" checked', self.client.get('/courses').text)
        self.assertEqual(self.count('bought_items'), 1)
        self.client.post('/courses')
        self.assertEqual(self.count('bought_items'), 0)

    def test_weight(self):
        yesterday = date.today() - timedelta(days=1)
        self.client.post('/poids', {'day': yesterday, 'weight': '81,5'})
        self.assertNotIn('<svg class="chart"', self.client.get('/poids').text)
        self.client.post('/poids', {'day': date.today(), 'weight': '80'})
        self.client.post('/poids', {'day': date.today(), 'weight': '80.5'})
        page = self.client.get('/poids').text
        self.assertIn('−1,0 kg', page)
        self.assertIn('<svg class="chart"', page)
        for bad in ({'day': date.today() + timedelta(days=1), 'weight': '80'},
                    {'day': yesterday, 'weight': '5'}):
            self.assertEqual(self.client.post('/poids', bad).status_code, 400)
        self.client.post('/poids', {'day': yesterday, 'action': 'retirer'})
        self.assertEqual(self.count('weights'), 1)

    def test_weight_chart_stays_in_its_frame(self):
        for kilos, goal in (([80, 80], None), ([80, 80], 80), ([95.3, 70.1, 88], 60), ([200, 40], 65)):
            history = [{'day': date(2026, 1, 1 + n), 'kg': kg} for n, kg in enumerate(kilos)]
            chart = space.weight_chart(history, goal)
            self.assertLessEqual(len(chart['ticks']), 7)
            for y in [point['y'] for point in chart['points']] + [tick['y'] for tick in chart['ticks']]:
                self.assertTrue(16 <= y <= 200, (kilos, goal, y))


if __name__ == '__main__':
    unittest.main()
