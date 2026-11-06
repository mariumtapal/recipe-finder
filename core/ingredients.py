"""Ingredient parsing.  >>> LANE A: NOT IMPLEMENTED YET <<<

Goal: turn raw recipe lines into structured data so pantry matching and the
shopping list work.

    "2 cloves garlic, minced"  ->  Ingredient(raw=..., name="garlic", quantity=2, unit="clove")

Plan: batch ALL of a recipe's lines into ONE llm.chat_json call (saves free-tier
quota), validate with a Pydantic model, and cache the result in the DB (save_recipe
already stores parsed ingredients) so each recipe is only parsed once.
"""
from .models import Ingredient


def parse_ingredients(raw_lines: list[str]) -> list[Ingredient]:
    raise NotImplementedError("Implement with core.llm.chat_json - see docs/TASKS.md")
