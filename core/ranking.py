"""Pantry matching and a simple scoring heuristic. Starter code: improve freely."""
import re

from .filters import NOT_REALLY
from .models import Ingredient, PantryItem, RatedRecipe, Recipe

# A word right BEFORE the pantry word that makes it a different product:
# "dairy-free butter", "cassava flour", "vegan cheese", "coconut milk".
_SPECIAL_BEFORE = {
    "vegan", "vegetarian", "plant-based", "plant", "meatless", "veggie", "vegetable",
    "non-dairy", "nondairy", "imitation", "mushroom", "free",
} | {w for phrases in NOT_REALLY.values() for p in phrases for w in p.split()[:-1]}
# A word right AFTER it that makes it a different product:
# pantry "garlic" is not "garlic powder", "rice" is not "rice vinegar".
_SPECIAL_AFTER = {
    "flour", "milk", "vinegar", "noodle", "paper", "starch", "butter", "cream", "sauce", "oil",
    "powder", "paste", "extract", "broth", "stock", "cheese", "syrup", "flake", "salt", "bouillon",
}


def _is_special_before(word: str) -> bool:
    return word in _SPECIAL_BEFORE or word.endswith("-free")


def pantry_covers(line: str, pantry_name: str) -> bool:
    """True if the pantry item really is this ingredient.

    'butter' covers '2 tbsp unsalted butter' but NOT '2 tbsp dairy-free butter';
    'flour' covers 'all-purpose flour' but NOT 'cassava flour' or 'gluten free flour';
    'garlic' covers '2 cloves garlic' but NOT '1 tsp garlic powder'.
    If your pantry item says the special part ('dairy-free butter'), it matches.
    """
    text, name = line.lower(), pantry_name.strip().lower()
    if not name:
        return False
    name_words = set(re.findall(r"[a-z]+(?:-[a-z]+)*", name))
    for m in re.finditer(rf"(?<![a-z]){re.escape(name)}(?:e?s)?(?![a-z])", text):
        before = re.findall(r"[a-z]+(?:-[a-z]+)*", text[: m.start()])[-3:]
        after = re.findall(r"[a-z]+", text[m.end():])[:1]
        if any(_is_special_before(w) and w not in name_words for w in before):
            continue
        if after and after[0].rstrip("s") in _SPECIAL_AFTER and after[0] not in name_words:
            continue
        return True
    return False


def split_by_pantry(
    recipe: Recipe, pantry: list[PantryItem]
) -> tuple[list[Ingredient], list[Ingredient]]:
    """Return (have, need): which ingredients are covered by the pantry.

    Matching is by word, e.g. pantry 'garlic' covers '2 cloves garlic, minced',
    but never assumes a special version (see pantry_covers).
    It ignores quantities for now (a TODO for the shopping-list work).
    """
    have, need = [], []
    for ing in recipe.ingredients:
        if any(pantry_covers(ing.text, p.name) for p in pantry):
            have.append(ing)
        else:
            need.append(ing)
    return have, need


def _tokens(ings: list[Ingredient]) -> set[str]:
    words: set[str] = set()
    for ing in ings:
        source = ing.name or ing.raw
        words.update(w for w in re.findall(r"[a-z]+", source.lower()) if len(w) > 2)
    return words


def score_recipe(
    recipe: Recipe, pantry: list[PantryItem], favorites: list[RatedRecipe]
) -> float:
    """0..1. 60% how much you already have, 40% overlap with ingredients of
    recipes you've rated highly."""
    if not recipe.ingredients:
        return 0.0
    have, _ = split_by_pantry(recipe, pantry)
    pantry_score = len(have) / len(recipe.ingredients)

    fav_words: set[str] = set()
    for fav in favorites:
        fav_words |= _tokens(fav.ingredients)
    mine = _tokens(recipe.ingredients)
    taste_score = len(mine & fav_words) / len(mine) if mine and fav_words else 0.0

    return 0.6 * pantry_score + 0.4 * taste_score
