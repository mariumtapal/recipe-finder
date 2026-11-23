"""Pantry matching and a simple scoring heuristic. Starter code: improve freely."""
import re

from .filters import NOT_REALLY
from .models import Ingredient, PantryItem, RatedRecipe, Recipe
from .textmatch import contains_term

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



def pantry_items_used(recipe: Recipe, pantry: list[PantryItem]) -> list[PantryItem]:
    """The pantry items this recipe uses, in recipe order, each once.

    Why not show the recipe's own lines ("2 cups all-purpose flour")? Those amounts
    are what the RECIPE needs, not what you have, so "You have: 2 cups flour" would be
    wrong when your pantry just says "flour"."""
    used: list[PantryItem] = []
    for ing in recipe.ingredients:
        for item in pantry:
            if item not in used and pantry_covers(ing.text, item.name):
                used.append(item)
    return used


def pantry_label(item: PantryItem) -> str:
    """'flour', or 'flour (5 lb)' only when the pantry lists an amount (same style as the Pantry page)."""
    if not item.quantity:
        return item.name
    return f"{item.name} ({item.quantity:g} {item.unit or ''})".replace(" )", ")")

def _tokens(ings: list[Ingredient]) -> set[str]:
    words: set[str] = set()
    for ing in ings:
        source = ing.name or ing.raw
        words.update(w for w in re.findall(r"[a-z]+", source.lower()) if len(w) > 2)
    return words


def score_recipe(
    recipe: Recipe,
    pantry: list[PantryItem],
    favorites: list[RatedRecipe],
    like_terms: list[str] | None = None,
) -> float:
    """0..1. 60% how much you already have, 40% overlap with ingredients of
    recipes you've rated highly. With like_terms (words for the user's likes, see
    core/preferences.py), 15% of the score goes to containing something they like."""
    if not recipe.ingredients:
        return 0.0
    have, _ = split_by_pantry(recipe, pantry)
    pantry_score = len(have) / len(recipe.ingredients)

    fav_words: set[str] = set()
    for fav in favorites:
        fav_words |= _tokens(fav.ingredients)
    mine = _tokens(recipe.ingredients)
    taste_score = len(mine & fav_words) / len(mine) if mine and fav_words else 0.0

    base = 0.6 * pantry_score + 0.4 * taste_score
    if not like_terms:
        return base
    text = " ".join([recipe.title] + [i.text for i in recipe.ingredients]).lower()
    liked = any(contains_term(text, t) for t in like_terms)
    return 0.85 * base + 0.15 * (1.0 if liked else 0.0)


# ------------------------------------------------------------ variety
# Words that say nothing about WHAT the dish is.
_GENERIC_TITLE_WORDS = {
    "recipe", "recipes", "easy", "quick", "fast", "best", "simple", "homemade", "perfect",
    "healthy", "minute", "minutes", "ultimate", "classic", "delicious", "the", "and", "with",
    "for", "your", "one", "pot", "pan", "dinner", "lunch", "breakfast", "dessert", "style",
}


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def dish_words(title: str, request: str = "") -> set[str]:
    """The words of a title that identify the KIND of dish ("mug", "cake"),
    leaving out filler ("easy") and the words the user searched for ("chocolate"),
    since every result shares those."""
    skip = {_stem(w) for w in re.findall(r"[a-z]+", request.lower())}
    words = {_stem(w) for w in re.findall(r"[a-z]+", title.lower()) if len(w) > 2}
    return {w for w in words if w not in skip and w not in _GENERIC_TITLE_WORDS}


# At most this many recipes of one kind of dish. 1 = never two salmon frittatas:
# with too few different dishes, the agent searches again or shows fewer recipes.
MAX_PER_KIND = 1


def pick_diverse(ranked: list[Recipe], n: int, request: str = "") -> list[Recipe]:
    """Choose up to n recipes from a best-first list without piling up one kind of dish.

    Why: a search for "chocolate" can return five mug cakes. Pass 1 skips any recipe
    whose title shares a dish word with one already chosen. Pass 2 tops up only up to
    MAX_PER_KIND of a kind (1 = no top-up) and never the same title twice, so we'd
    rather show fewer recipes than near-copies."""
    chosen = distinct_kinds(ranked, n, request)
    titles = {_norm_title(r.title) for r in chosen}
    for r in ranked:
        if len(chosen) >= n:
            break
        if r in chosen or _norm_title(r.title) in titles:
            continue
        words = dish_words(r.title, request)
        same = sum(1 for c in chosen if dish_words(c.title, request) & words)
        if same < MAX_PER_KIND:
            chosen.append(r)
            titles.add(_norm_title(r.title))
    return chosen


def _norm_title(title: str) -> str:
    return " ".join(re.findall(r"[a-z]+", title.lower()))


def distinct_kinds(ranked: list[Recipe], n: int, request: str = "") -> list[Recipe]:
    """Up to n recipes that are all different kinds of dish (pass 1 only)."""
    chosen: list[Recipe] = []
    used: set[str] = set()
    for r in ranked:
        words = dish_words(r.title, request)
        if len(chosen) < n and not (words & used):
            chosen.append(r)
            used |= words
    return chosen
