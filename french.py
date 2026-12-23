"""French vocabulary: the recipes are in English, the visitors write in French."""
import html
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
# Name on the shopping list -> spellings in the dataset
SHOPPING_NAMES = {
    'œufs': 'egg|eggs|egg yolk|egg yolks|egg white|egg whites|hard-boiled eggs|large eggs',
    'beurre': 'butter|unsalted butter|salted butter',
    'sucre': 'sugar|granulated sugar|white sugar|caster sugar',
    'sucre roux': 'brown sugar|light brown sugar|dark brown sugar|dark brown sugar',
    'sucre glace': "powdered sugar|confectioners' sugar|icing sugar",
    'oignons': 'onion|onions|yellow onion|white onion|sweet onion|yellow onions',
    'oignons rouges': 'red onion|red onions',
    'oignons verts': 'green onion|green onions|scallion|scallions|spring onions',
    'échalotes': 'shallot|shallots',
    "huile d'olive": 'olive oil|extra virgin olive oil|extra-virgin olive oil',
    'huile de colza': 'canola oil',
    'huile végétale': 'vegetable oil',
    'huile de sésame': 'sesame oil',
    'ail': 'garlic|garlic clove|garlic cloves|fresh garlic|minced garlic clove',
    'ail en poudre': 'garlic powder',
    'oignon en poudre': 'onion powder',
    'lait': 'milk|skim milk|nonfat milk|whole milk|low-fat milk|2% low-fat milk|1% low-fat milk',
    'lait ribot': 'buttermilk',
    'lait concentré': 'evaporated milk',
    'lait concentré sucré': 'sweetened condensed milk',
    'lait de coco': 'coconut milk|light coconut milk',
    'lait de soja': 'soymilk',
    'farine': 'flour|all-purpose flour|plain flour|unbleached all-purpose flour|white flour|unbleached flour|cake flour|bread flour',
    'farine complète': 'whole wheat flour|white whole wheat flour',
    'levure chimique': 'baking powder',
    'bicarbonate de soude': 'baking soda|bicarbonate of soda',
    'levure de boulanger': 'yeast|dry yeast|active dry yeast|instant yeast',
    'fécule de maïs': 'cornstarch|cornflour',
    'semoule de maïs': 'cornmeal|yellow cornmeal',
    'sel': 'salt|kosher salt|sea salt|coarse salt|table salt',
    'poivre': 'pepper|black pepper|fresh ground black pepper|ground black pepper|fresh ground pepper|ground pepper|white pepper|peppercorns|black peppercorns',
    'paprika': 'paprika|smoked paprika|sweet paprika',
    'cannelle': 'cinnamon|ground cinnamon|cinnamon stick|cinnamon sticks',
    'muscade': 'nutmeg|ground nutmeg',
    'cumin': 'cumin|ground cumin|cumin seed|cumin seeds|cumin powder',
    'curcuma': 'turmeric|ground turmeric|turmeric powder',
    'curry en poudre': 'curry powder',
    'piment de Cayenne': 'cayenne|cayenne pepper|ground cayenne pepper',
    'piment en poudre': 'chili powder',
    'flocons de piment': 'red pepper flakes|crushed red pepper flakes|crushed red pepper',
    'clous de girofle': 'clove|cloves|ground cloves|whole cloves',
    'piment de la Jamaïque': 'allspice|ground allspice',
    'coriandre moulue': 'ground coriander',
    'gingembre moulu': 'ground ginger',
    'gingembre': 'ginger|fresh ginger|gingerroot|fresh gingerroot',
    'laurier': 'bay leaf|bay leaves',
    'thym': 'thyme|dried thyme|fresh thyme',
    'origan': 'oregano|dried oregano|fresh oregano',
    'basilic': 'basil|fresh basil|dried basil|basil leaves|fresh basil leaf|fresh basil leaves',
    'persil': 'parsley|fresh parsley|dried parsley|flat leaf parsley|fresh flat-leaf parsley',
    'coriandre fraîche': 'cilantro|fresh cilantro|fresh coriander|cilantro leaf',
    'romarin': 'rosemary|fresh rosemary|dried rosemary',
    'aneth': 'dill|fresh dill|dried dill',
    'ciboulette': 'chives|fresh chives',
    'menthe': 'mint|fresh mint|of fresh mint|mint leaf|mint leaves',
    'sauge': 'sage|fresh sage|dried sage',
    'herbes italiennes': 'italian seasoning|dried italian seasoning',
    'parmesan': 'parmesan cheese|parmigiano-reggiano cheese|fresh parmesan cheese',
    'cheddar': 'cheddar cheese|sharp cheddar cheese|low-fat cheddar cheese|reduced-fat cheddar cheese',
    'mozzarella': 'mozzarella cheese|part-skim mozzarella cheese|fresh mozzarella cheese',
    'feta': 'feta cheese',
    'ricotta': 'ricotta cheese|part-skim ricotta cheese',
    'fromage': 'cheese',
    'fromage frais à tartiner': 'cream cheese|low-fat cream cheese|light cream cheese',
    'fromage blanc': 'cottage cheese|low fat cottage cheese',
    'emmental': 'swiss cheese',
    'gruyère': 'gruyere cheese',
    'bleu': 'blue cheese',
    'monterey jack': 'monterey jack cheese',
    'provolone': 'provolone cheese',
    'crème aigre': 'sour cream|low-fat sour cream|reduced-fat sour cream|light sour cream|nonfat sour cream',
    'crème liquide': 'heavy cream|heavy whipping cream|whipping cream|cream|half-and-half',
    'yaourt nature': 'plain yogurt|yogurt|nonfat plain yogurt|plain low-fat yogurt|plain nonfat yogurt|greek yogurt',
    'mayonnaise': 'mayonnaise|light mayonnaise|low-fat mayonnaise',
    'jus de citron': 'lemon juice|fresh lemon juice|juice of',
    'jus de citron vert': 'lime juice|fresh lime juice',
    'citrons': 'lemon|lemons|lemon zest|lemon peel|zest of',
    'citrons verts': 'lime|limes|lime zest',
    'oranges': 'orange|oranges|orange zest',
    'pommes': 'apple|apples|granny smith apples',
    'bananes': 'banana|bananas|ripe bananas',
    'ananas': 'pineapple|crushed pineapple|pineapple chunks',
    'fraises': 'strawberry|strawberries|fresh strawberries|frozen strawberries',
    'framboises': 'raspberries|fresh raspberries|frozen raspberries',
    'myrtilles': 'blueberries|fresh blueberries|frozen blueberries',
    'mangue': 'mango|mangoes',
    'avocats': 'avocado|avocados',
    'raisins secs': 'raisins|golden raisin|golden raisins',
    'cranberries séchées': 'dried cranberries',
    'dattes': 'dates',
    'noix de coco': 'coconut|flaked coconut|shredded coconut',
    'compote de pommes': 'applesauce|unsweetened applesauce',
    'tomates': 'tomatoes|tomato|plum tomatoes|roma tomatoes|fresh tomatoes|ripe tomatoes',
    'tomates cerises': 'cherry tomatoes|grape tomatoes',
    'tomates en dés': 'diced tomatoes|crushed tomatoes|chopped tomatoes|stewed tomatoes|canned tomatoes|whole tomatoes',
    'tomates séchées': 'sun-dried tomatoes|sun-dried tomato',
    'concentré de tomate': 'tomato paste',
    'sauce tomate': 'tomato sauce|tomato puree|marinara sauce',
    'carottes': 'carrot|carrots|baby carrots',
    'céleri': 'celery|celery rib|celery ribs|celery stalks|celery stalk',
    'pommes de terre': 'potato|potatoes|russet potatoes|red potatoes|baking potatoes|new potatoes',
    'patates douces': 'sweet potato|sweet potatoes',
    'courgettes': 'zucchini',
    'aubergine': 'eggplant|eggplants',
    'poivrons': 'bell pepper|bell peppers|green pepper|green peppers|green bell pepper|red bell pepper|red bell peppers|yellow bell pepper|red pepper|green bell peppers|roasted red peppers|orange bell pepper',
    'champignons': 'mushroom|mushrooms|fresh mushrooms|button mushrooms|white mushrooms|cremini mushrooms',
    'brocoli': 'broccoli|broccoli florets|broccoli floret',
    'chou-fleur': 'cauliflower|cauliflower florets',
    'chou': 'cabbage|green cabbage|red cabbage',
    'épinards': 'spinach|fresh spinach|frozen chopped spinach|baby spinach|fresh baby spinach|baby spinach leaves',
    'salade verte': 'lettuce|romaine lettuce|iceberg lettuce',
    'concombre': 'cucumber|cucumbers',
    'poireaux': 'leek|leeks',
    'asperges': 'asparagus|fresh asparagus|asparagus spears',
    'haricots verts': 'green beans|fresh green beans',
    'petits pois': 'peas|frozen peas|green peas|frozen green pea|frozen green peas',
    'maïs': 'corn|frozen corn|corn kernels|whole kernel corn|frozen corn kernels',
    'potiron': 'pumpkin|pumpkin puree|canned pumpkin',
    'courge butternut': 'butternut squash',
    'olives noires': 'black olives|kalamata olive|kalamata olives|ripe olives',
    'olives vertes': 'green olives|pimento stuffed olives',
    'câpres': 'capers',
    'piments verts': 'green chilies|jalapeno|jalapenos|jalapeno pepper|jalapeno peppers|green chili',
    'haricots noirs': 'black beans',
    'haricots rouges': 'kidney beans|red kidney beans|dark red kidney beans',
    'haricots blancs': 'white beans|cannellini beans|great northern beans|navy beans',
    'haricots pinto': 'pinto beans',
    'pois chiches': 'chickpeas|garbanzo beans',
    'lentilles': 'lentils|red lentils|green lentils|brown lentils',
    'riz': 'rice|cooked rice|white rice|long-grain rice|basmati rice|long grain rice|jasmine rice|instant rice|long grain white rice',
    'riz complet': 'brown rice|cooked brown rice|long grain brown rice',
    'riz arborio': 'arborio rice',
    'quinoa': 'quinoa',
    'couscous': 'couscous',
    'boulgour': 'bulgur|bulgur wheat',
    "flocons d'avoine": 'oats|rolled oats|oatmeal|old fashioned oats|quick oats|quick-cooking oats|old-fashioned oatmeal',
    'pâtes': 'pasta|elbow macaroni|penne|penne pasta|fettuccine|linguine|macaroni|angel hair pasta|orzo pasta|rigatoni pasta|whole wheat pasta|pasta shells',
    'spaghetti': 'spaghetti|whole wheat spaghetti',
    'nouilles aux œufs': 'egg noodles',
    'tortillas': 'flour tortillas|corn tortillas|tortillas|flour tortilla|corn tortilla|whole wheat tortillas',
    'pain': 'bread|white bread|whole wheat bread|french bread|italian bread',
    'chapelure': 'breadcrumbs|dry breadcrumbs|panko breadcrumbs|fresh breadcrumbs|italian breadcrumbs|breadcrumb',
    'poulet': 'chicken|cooked chicken|cooked chicken breasts',
    'blancs de poulet': 'chicken breast|chicken breasts|boneless skinless chicken breasts|boneless skinless chicken breast|boneless skinless chicken breast halves|boneless chicken breasts',
    'hauts de cuisse de poulet': 'chicken thighs|boneless skinless chicken thighs',
    'dinde hachée': 'ground turkey|lean ground turkey',
    'bœuf haché': 'ground beef|lean ground beef|extra lean ground beef|ground chuck|hamburger',
    'porc haché': 'ground pork',
    'bacon': 'bacon|cooked bacon|bacon bits|turkey bacon',
    'jambon': 'ham|cooked ham',
    'jambon cru': 'prosciutto',
    'crevettes': 'shrimp|large shrimp|medium shrimp|raw shrimp|cooked shrimp',
    'saumon': 'salmon|salmon fillets|salmon fillet|smoked salmon',
    'thon': 'tuna|tuna in water|solid white tuna|albacore tuna',
    'tofu': 'tofu|firm tofu|extra firm tofu|silken tofu',
    'bouillon de poulet': 'chicken broth|low sodium chicken broth|chicken stock|reduced-sodium chicken broth|fat-free low-sodium chicken broth|chicken bouillon cube',
    'bouillon de bœuf': 'beef broth|beef stock|low sodium beef broth',
    'bouillon de légumes': 'vegetable broth|vegetable stock|low sodium vegetable broth',
    'sauce soja': 'soy sauce|low sodium soy sauce|light soy sauce|reduced sodium soy sauce',
    'sauce Worcestershire': 'worcestershire sauce',
    'sauce piquante': 'tabasco sauce|hot sauce|hot pepper sauce',
    'sauce barbecue': 'barbecue sauce',
    'nuoc-mâm': 'fish sauce|thai fish sauce',
    'sauce hoisin': 'hoisin sauce',
    'ketchup': 'ketchup|catsup',
    'moutarde': 'mustard|prepared mustard|yellow mustard|dry mustard|mustard powder',
    'moutarde de Dijon': 'dijon mustard',
    'salsa': 'salsa',
    'vinaigre': 'vinegar|white vinegar|white wine vinegar|red wine vinegar|distilled white vinegar',
    'vinaigre de cidre': 'cider vinegar|apple cider vinegar',
    'vinaigre balsamique': 'balsamic vinegar',
    'vinaigre de riz': 'rice vinegar|rice wine vinegar',
    'vin blanc': 'white wine|dry white wine',
    'vin rouge': 'red wine|dry red wine',
    'miel': 'honey',
    "sirop d'érable": 'maple syrup|pure maple syrup',
    'mélasse': 'molasses',
    'vanille': 'vanilla|vanilla extract|pure vanilla extract|vanilla essence',
    'cacao en poudre': 'cocoa powder|unsweetened cocoa powder|cocoa|unsweetened cocoa',
    'pépites de chocolat': 'chocolate chips|semi-sweet chocolate chips|semisweet chocolate chips',
    'chocolat noir': 'bittersweet chocolate|semisweet chocolate|dark chocolate',
    'beurre de cacahuète': 'peanut butter|creamy peanut butter|crunchy peanut butter',
    'cacahuètes': 'peanuts|dry roasted peanuts',
    'noix': 'walnuts|walnut',
    'noix de pécan': 'pecans|pecan halves',
    'amandes': 'almonds|sliced almonds|slivered almonds',
    'pignons de pin': 'pine nuts',
    'graines de sésame': 'sesame seeds|sesame seed|toasted sesame seeds',
    'margarine': 'margarine',
    'bière': 'beer',
    'rhum': 'rum',
    'eau': 'water|boiling water|cold water|warm water|hot water|ice water|ice|ice cubes',
    'café': 'coffee|instant coffee',
    "jus d'orange": 'orange juice|fresh orange juice',
    'garam masala': 'garam masala',
    'édulcorant': 'splenda sugar substitute|splenda granular|sugar substitute|artificial sweetener',
}
ENGLISH_TO_SHOPPING = {english: name for name, spellings in SHOPPING_NAMES.items()
                       for english in spellings.split('|')}
NOT_BOUGHT = {'eau'}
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


def ingredient(english):
    """French name of a dataset ingredient for the shopping list; unchanged if unknown."""
    english = html.unescape(english).strip()
    return ENGLISH_TO_SHOPPING.get(english.lower(), english)
