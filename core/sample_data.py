"""Fake recipes so the UI can be built and demoed before the real pipeline exists.
Set USE_FAKE_RECOMMEND=1 in .env to use them. These are made-up examples; the
URLs are placeholders, not real pages."""
from .models import Ingredient, Recipe


def _r(title, minutes, site, lines, why):
    return Recipe(
        url=f"https://example.com/{title.lower().replace(' ', '-')}",
        title=title,
        total_minutes=minutes,
        source_site=site,
        ingredients=[Ingredient(raw=line, name=name) for line, name in lines],
        why_it_fits=why,
    )


SAMPLE_RECIPES: list[Recipe] = [
    _r("Lemon Garlic Salmon", 25, "example.com",
       [("2 salmon fillets", "salmon"), ("2 cloves garlic, minced", "garlic"),
        ("1 lemon, juiced", "lemon"), ("1 tbsp olive oil", "olive oil")],
       "Quick, and you already have garlic and olive oil."),
    _r("Sheet Pan Chicken and Broccoli", 35, "example.com",
       [("2 chicken breasts", "chicken"), ("1 head broccoli", "broccoli"),
        ("2 tbsp olive oil", "olive oil"), ("1 tsp paprika", "paprika")],
       "Minimal cleanup and uses one pan."),
    _r("15-Minute Garlic Noodles", 15, "example.com",
       [("200 g spaghetti", "spaghetti"), ("4 cloves garlic", "garlic"),
        ("2 tbsp butter", "butter"), ("1/4 cup grated parmesan", "parmesan")],
       "Very fast, pantry-friendly."),
    _r("Black Bean Tacos", 20, "example.com",
       [("1 can black beans", "black beans"), ("8 small tortillas", "tortillas"),
        ("1 avocado", "avocado"), ("1 lime", "lime")],
       "Vegetarian and ready in 20 minutes."),
    _r("Shrimp Fried Rice", 30, "example.com",
       [("300 g shrimp", "shrimp"), ("2 cups cooked rice", "rice"),
        ("2 eggs", "egg"), ("2 tbsp soy sauce", "soy sauce")],
       "Great way to use leftover rice."),
    _r("Creamy Tomato Pasta", 25, "example.com",
       [("250 g penne", "penne"), ("1 can crushed tomatoes", "tomatoes"),
        ("1/2 cup cream", "cream"), ("2 cloves garlic", "garlic")],
       "Comforting and quick."),
]


def fake_recipes(request: str, max_minutes: int, n: int = 5) -> list[Recipe]:
    """Return up to n sample recipes, preferring ones within the time limit."""
    within = [r for r in SAMPLE_RECIPES if (r.total_minutes or 999) <= max_minutes]
    rest = [r for r in SAMPLE_RECIPES if r not in within]
    return (within + rest)[:n]
