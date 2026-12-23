"""French vocabulary: the recipes are in English, the visitors write in French."""
import re
import unicodedata

# French ingredient or dish (without accents, singular) -> English name in the dataset
WORDS = {
    'abricot': 'apricots', 'agneau': 'lamb', 'ail': 'garlic', 'amande': 'almonds', 'ananas': 'pineapple',
    'aneth': 'dill', 'artichaut': 'artichoke hearts', 'asperge': 'asparagus', 'aubergine': 'eggplant',
    'avocat': 'avocado', 'avoine': 'oats', 'bacon': 'bacon', 'banane': 'bananas', 'basilic': 'basil',
    'betterave': 'beets', 'beurre': 'butter', 'beurre de cacahuete': 'peanut butter', 'biere': 'beer',
    'biscuit': 'cookies', 'blanc de poulet': 'chicken breasts', 'boeuf': 'beef', 'boeuf hache': 'ground beef',
    'bouillon de poulet': 'chicken broth', 'bouillon de legume': 'vegetable broth',
    'bouillon de boeuf': 'beef broth', 'brocoli': 'broccoli', 'cacahuete': 'peanuts', 'cacao': 'cocoa powder',
    'cafe': 'coffee', 'canard': 'duck', 'cannelle': 'cinnamon', 'capre': 'capers', 'carotte': 'carrots',
    'celeri': 'celery', 'cerise': 'cherries', 'champignon': 'mushrooms', 'chocolat': 'chocolate',
    'chou': 'cabbage', 'chou fleur': 'cauliflower', 'ciboulette': 'chives', 'citron': 'lemon',
    'citron vert': 'lime', 'citrouille': 'pumpkin', 'concentre de tomate': 'tomato paste',
    'concombre': 'cucumber', 'coriandre': 'cilantro', 'courge': 'squash', 'courgette': 'zucchini',
    'crabe': 'crab', 'creme': 'cream', 'creme fraiche': 'sour cream', 'crepe': 'crepes',
    'crevette': 'shrimp', 'cumin': 'cumin', 'curcuma': 'turmeric', 'curry': 'curry powder', 'datte': 'dates',
    'dinde': 'turkey', 'eau': 'water', 'echalote': 'shallots', 'epinard': 'spinach', 'farine': 'flour',
    'farine complete': 'whole wheat flour', 'fenouil': 'fennel', 'feta': 'feta cheese', 'feve': 'fava beans',
    'figue': 'figs', 'flocon d avoine': 'rolled oats', 'fraise': 'strawberries', 'framboise': 'raspberries',
    'fromage': 'cheese', 'fromage blanc': 'cottage cheese', 'fromage de chevre': 'goat cheese',
    'gateau': 'cake', 'gingembre': 'ginger', 'glace': 'ice cream', 'haricot': 'beans',
    'haricot blanc': 'white beans', 'haricot noir': 'black beans', 'haricot rouge': 'kidney beans',
    'haricot vert': 'green beans', 'huile': 'oil', 'huile d olive': 'olive oil', 'jambon': 'ham',
    'jus de citron': 'lemon juice', 'jus d orange': 'orange juice', 'lait': 'milk',
    'lait de coco': 'coconut milk', 'laitue': 'lettuce', 'laurier': 'bay leaves', 'legume': 'vegetables',
    'lentille': 'lentils', 'levure': 'yeast', 'levure chimique': 'baking powder', 'maizena': 'cornstarch',
    'mais': 'corn', 'mangue': 'mango', 'margarine': 'margarine', 'mayonnaise': 'mayonnaise',
    'menthe': 'mint', 'miel': 'honey', 'mouton': 'lamb', 'moutarde': 'mustard', 'mozzarella': 'mozzarella cheese',
    'muscade': 'nutmeg', 'myrtille': 'blueberries', 'navet': 'turnips', 'noisette': 'hazelnuts',
    'noix': 'walnuts', 'noix de coco': 'coconut', 'oeuf': 'eggs', 'oignon': 'onion',
    'oignon rouge': 'red onion', 'oignon vert': 'green onions', 'olive': 'olives',
    'olive noire': 'black olives', 'orange': 'oranges', 'origan': 'oregano', 'pain': 'bread',
    'paprika': 'paprika', 'parmesan': 'parmesan cheese', 'pasteque': 'watermelon',
    'patate douce': 'sweet potatoes', 'pate': 'pasta', 'peche': 'peaches', 'persil': 'parsley',
    'petit pois': 'peas', 'piment': 'chili', 'poire': 'pears', 'poireau': 'leeks',
    'pois chiche': 'chickpeas', 'poisson': 'fish', 'poivre': 'pepper', 'poivron': 'bell pepper',
    'poivron rouge': 'red bell pepper', 'poivron vert': 'green bell pepper', 'pomme': 'apples',
    'pomme de terre': 'potatoes', 'porc': 'pork', 'potiron': 'pumpkin', 'poulet': 'chicken',
    'quinoa': 'quinoa', 'radis': 'radishes', 'raisin': 'grapes', 'raisin sec': 'raisins',
    'ricotta': 'ricotta cheese', 'riz': 'rice', 'riz complet': 'brown rice', 'romarin': 'rosemary',
    'salade': 'salad', 'salade verte': 'lettuce', 'sarrasin': 'buckwheat', 'sauce soja': 'soy sauce',
    'sauce tomate': 'tomato sauce', 'saucisse': 'sausage', 'sauge': 'sage', 'saumon': 'salmon',
    'sel': 'salt', 'semoule': 'couscous', 'sesame': 'sesame seeds', 'sirop d erable': 'maple syrup',
    'soja': 'soy', 'soupe': 'soup', 'spaghetti': 'spaghetti', 'sucre': 'sugar', 'sucre glace': 'powdered sugar',
    'sucre roux': 'brown sugar', 'tarte': 'pie', 'thon': 'tuna', 'thym': 'thyme', 'tofu': 'tofu',
    'tomate': 'tomatoes', 'tomate cerise': 'cherry tomatoes', 'vanille': 'vanilla', 'veau': 'veal',
    'viande': 'meat', 'viande hachee': 'ground beef', 'vin blanc': 'white wine', 'vin rouge': 'red wine',
    'vinaigre': 'vinegar', 'yaourt': 'yogurt', 'yaourt nature': 'plain yogurt',
}
# Too general to be an ingredient in the dataset: most common kind used by the analysis
GENERIC_INGREDIENTS = {
    'crabe': 'lump crabmeat', 'creme': 'heavy cream', 'haricot': 'kidney beans', 'huile': 'canola oil',
    'levure': 'active dry yeast', 'olive': 'black olives', 'piment': 'green chilies',
    'poisson': 'cod', 'salade': 'lettuce', 'sarrasin': 'buckwheat flour',
}
STOP_WORDS = {'a', 'au', 'aux', 'avec', 'de', 'des', 'du', 'en', 'et', 'la', 'le', 'les', 'un', 'une',
              'd', 'l', 'the', 'and', 'with', 'of', 'in'}
LONGEST = max(len(words.split()) for words in WORDS)

CATEGORIES = {
    'Dessert': 'Dessert', 'Lunch/Snacks': 'Déjeuner et encas', 'One Dish Meal': 'Plat unique',
    'Vegetable': 'Légumes', 'Breakfast': 'Petit-déjeuner', 'Beverages': 'Boisson', 'Chicken': 'Poulet',
    'Chicken Breast': 'Blanc de poulet', 'Pork': 'Porc', 'Meat': 'Viande', 'Potato': 'Pommes de terre',
    'Breads': 'Pain', '< 60 Mins': "Moins d'une heure", '< 30 Mins': 'Moins de 30 minutes',
    '< 15 Mins': 'Moins de 15 minutes', '< 4 Hours': 'Moins de 4 heures', 'Quick Breads': 'Pain rapide',
    'Sauces': 'Sauce', 'Cheese': 'Fromage', 'Pie': 'Tarte', 'Low Protein': 'Pauvre en protéines',
    'Bar Cookie': 'Biscuits en barre', 'Stew': 'Ragoût', 'Beans': 'Haricots', 'Frozen Desserts': 'Dessert glacé',
    'Smoothies': 'Smoothie', 'Drop Cookies': 'Biscuits', 'Poultry': 'Volaille', 'Cheesecake': 'Cheesecake',
    'Low Cholesterol': 'Pauvre en cholestérol', 'Salad Dressings': 'Sauce salade',
    'Yeast Breads': 'Pain levé', 'Steak': 'Steak', 'European': 'Cuisine européenne', 'Candy': 'Confiserie',
    'Very Low Carbs': 'Très pauvre en glucides', 'Spreads': 'Tartinade', 'Onions': 'Oignons',
    'Curries': 'Curry', 'Savory Pies': 'Tarte salée', 'Rice': 'Riz', 'Chowders': 'Soupe épaisse',
    'Yam/Sweet Potato': 'Patate douce', 'Grains': 'Céréales', 'Corn': 'Maïs', 'Asian': 'Cuisine asiatique',
    'Fruit': 'Fruits', 'Lamb/Sheep': 'Agneau', 'Mexican': 'Cuisine mexicaine', 'Crab': 'Crabe',
    'Spinach': 'Épinards', 'Punch Beverage': 'Punch', 'Spaghetti': 'Spaghetti',
    'Chicken Thigh & Leg': 'Cuisse de poulet', 'Healthy': 'Équilibré', 'Tuna': 'Thon',
    'Greens': 'Légumes verts', 'Ham': 'Jambon', 'Cauliflower': 'Chou-fleur', 'Clear Soup': 'Soupe claire',
    'Whole Chicken': 'Poulet entier', 'Gelatin': 'Gélatine', 'Tarts': 'Tartelettes',
    'Black Beans': 'Haricots noirs', 'Peppers': 'Poivrons', 'Weeknight': 'Soir de semaine',
    'Shakes': 'Milk-shake', 'Roast Beef': 'Rôti de bœuf', 'High Protein': 'Riche en protéines',
    'Apple': 'Pomme', 'Penne': 'Penne', 'Lentil': 'Lentilles', 'Long Grain Rice': 'Riz long',
    'Scones': 'Scones', 'White Rice': 'Riz blanc', 'Soy/Tofu': 'Soja et tofu', 'Kid Friendly': 'Pour les enfants',
    'Pineapple': 'Ananas', 'For Large Groups': 'Pour les grandes tablées', 'Vegan': 'Végane',
    'Brown Rice': 'Riz complet', 'Stocks': 'Bouillon', 'Easy': 'Facile', 'Halibut': 'Flétan', 'Veal': 'Veau',
    'Oranges': 'Orange', 'Pasta Shells': 'Pâtes', 'Brunch': 'Brunch', 'Chinese': 'Cuisine chinoise',
    'Greek': 'Cuisine grecque', 'Lemon': 'Citron', 'Tilapia': 'Tilapia', 'Thai': 'Cuisine thaïe',
    'Summer': 'Été', 'Cajun': 'Cuisine cajun', 'Strawberry': 'Fraise', 'Australian': 'Cuisine australienne',
    'Meatloaf': 'Pain de viande', 'Canadian': 'Cuisine canadienne', 'Lactose Free': 'Sans lactose',
    'Mussels': 'Moules', 'Turkey Breasts': 'Blanc de dinde', 'Mashed Potatoes': 'Purée',
    'Berries': 'Fruits rouges', 'Catfish': 'Poisson-chat', 'Meatballs': 'Boulettes', 'Oatmeal': "Flocons d'avoine",
    'Short Grain Rice': 'Riz rond', 'Medium Grain Rice': 'Riz', 'Lobster': 'Homard', 'Duck': 'Canard',
    'Whole Turkey': 'Dinde entière', 'Beef Organ Meats': 'Abats de bœuf', 'Tex Mex': 'Tex-mex',
    'Coconut': 'Noix de coco', 'Sourdough Breads': 'Pain au levain', 'Tropical Fruits': 'Fruits tropicaux',
}
UNITS = {'day': 'j', 'hour': 'h', 'minute': 'min', 'second': 's'}


def plain(text):
    """Lower case, without accents or punctuation: "Crème d'œufs" -> "creme d oeufs"."""
    text = text.lower().replace('œ', 'oe').replace('’', ' ')
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode()
    return ' '.join(re.findall(r'[a-z0-9]+', text))


def french_singular(word):
    return word[:-1] if len(word) > 3 and word[-1] in 'sx' and word not in WORDS else word


def singular(word):
    """Rough English singular, enough to match "tomatoes" with "tomato"."""
    if len(word) > 4 and word.endswith('ies'):
        return word[:-3] + 'y'
    if len(word) > 4 and word.endswith('oes'):
        return word[:-2]
    if len(word) > 3 and word.endswith('s') and not word.endswith('ss'):
        return word[:-1]
    return word


def english_words(text):
    """Words used in the search index."""
    return {singular(word) for word in plain(text).split() if word not in STOP_WORDS}


def translate_ingredient(text):
    """English name of a French ingredient, or None."""
    words = plain(text).split()
    key = ' '.join(french_singular(word) for word in words)
    return WORDS.get(' '.join(words)) or WORDS.get(key)


def translate_query(text):
    """Split a search into groups: [(what was typed, {English words})]."""
    words = plain(text).split()
    groups = []
    start = 0
    while start < len(words):
        for size in range(min(LONGEST, len(words) - start), 0, -1):
            typed = ' '.join(words[start:start + size])
            english = translate_ingredient(typed)
            if english:
                break
        else:
            english = typed
        if english_words(english):
            groups.append((typed, english_words(english)))
        start += size
    return groups


def category(name):
    return CATEGORIES.get(name, name)


def minutes(cook_time):
    """'1 hour, 5 minutes' -> 65; None when unknown."""
    found = re.findall(r'(\d+) (day|hour|minute)', cook_time or '')
    return sum(int(n) * {'day': 1440, 'hour': 60, 'minute': 1}[unit] for n, unit in found) or None


def duration(cook_time):
    """'1 hour, 5 minutes' -> '1 h 5 min'; '' when unknown."""
    found = re.findall(r'(\d+) (day|hour|minute|second)', cook_time or '')
    return ' '.join(f'{n}\u00a0{UNITS[unit]}' for n, unit in found)
