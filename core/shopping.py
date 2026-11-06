"""Shopping list logic.  >>> LANE B: BASIC VERSION ONLY <<<

The UI already lets you add missing ingredients one recipe at a time
(see pages/3_Find_Dinner.py). Still to build:
  - merge duplicates across recipes (two recipes need onions -> one line, quantities added)
  - convert compatible units (tsp/tbsp/cup, g/kg/oz/lb)
  - subtract what's in the pantry (using quantities, not just names)
  - group by category (produce, dairy, pantry...)
"""
from .models import PantryItem, Recipe, ShoppingItem


def build_shopping_list(recipes: list[Recipe], pantry: list[PantryItem]) -> list[ShoppingItem]:
    raise NotImplementedError("See docs/TASKS.md")
