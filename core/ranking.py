"""Pantry matching and a simple scoring heuristic. Starter code: improve freely."""
import re

from .models import Ingredient, PantryItem, RatedRecipe, Recipe
from .textmatch import contains_term


def split_by_pantry(
    recipe: Recipe, pantry: list[PantryItem]
) -> tuple[list[Ingredient], list[Ingredient]]:
    """Return (have, need): which ingredients are covered by the pantry.

    Matching is by word, e.g. pantry 'garlic' covers '2 cloves garlic, minced'.
    It ignores quantities for now (a TODO for the shopping-list work).
    """
    have, need = [], []
    for ing in recipe.ingredients:
        if any(contains_term(ing.text, p.name) for p in pantry):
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
