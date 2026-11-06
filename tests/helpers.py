from core.models import Ingredient, Recipe


def make_recipe(title="Test dish", minutes=20, lines=("1 cup rice",), url=None):
    return Recipe(
        url=url or f"https://example.com/{title.lower().replace(' ', '-')}",
        title=title,
        total_minutes=minutes,
        ingredients=[Ingredient(raw=line) for line in lines],
    )
