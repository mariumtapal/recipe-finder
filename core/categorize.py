"""Automatic recipe categories, decided by plain keyword rules on the title.

Why code and not the LLM: it's free, instant, works offline, and can't hit a
rate limit. It's only a starting guess; the user can always change it (the
override is stored by core/db.py).
"""
import re

from .models import Recipe

DEFAULT_CATEGORY = "Main dish"

# First match wins, so more specific categories come first.
_RULES: list[tuple[str, set[str]]] = [
    ("Dessert", {
        "cake", "cookie", "brownie", "pudding", "mousse", "pie", "tart", "fudge", "cupcake",
        "dessert", "ice", "cream", "cobbler", "crumble", "truffle", "candy", "sorbet", "custard",
        "donut", "doughnut", "cheesecake", "macaron", "bar", "bark", "popsicle", "smoothie",
    }),
    ("Breakfast", {
        "breakfast", "pancake", "waffle", "omelet", "omelette", "oatmeal", "granola", "muffin",
        "scramble", "frittata", "toast", "porridge", "crepe", "brunch", "bagel", "shakshuka",
    }),
    ("Soup & stew", {"soup", "stew", "chili", "chowder", "broth", "bisque", "curry", "ramen"}),
    ("Salad", {"salad", "slaw", "bowl"}),
    ("Pasta & noodles", {
        "pasta", "spaghetti", "lasagna", "noodle", "noodles", "macaroni", "fettuccine", "penne",
        "linguine", "gnocchi", "mac",
    }),
    ("Sandwich & wrap", {
        "sandwich", "burger", "wrap", "taco", "tacos", "burrito", "quesadilla", "sub", "pizza",
        "panini", "slider", "sliders", "gyro",
    }),
    ("Seafood", {
        "salmon", "shrimp", "fish", "tuna", "cod", "tilapia", "scallop", "scallops", "crab",
        "lobster", "prawn", "prawns", "trout",
    }),
    ("Side & snack", {
        "side", "dip", "snack", "fries", "bites", "hummus", "guacamole", "salsa", "appetizer",
        "rolls", "roll", "bread",
    }),
]

CATEGORIES = [name for name, _ in _RULES] + [DEFAULT_CATEGORY]


def auto_category(recipe: Recipe) -> str:
    """Best guess from the title. Falls back to DEFAULT_CATEGORY."""
    words = set(re.findall(r"[a-z]+", recipe.title.lower()))
    words |= {w[:-1] for w in words if w.endswith("s")}  # "pancakes" -> "pancake"
    for name, keywords in _RULES:
        if words & keywords:
            return name
    return DEFAULT_CATEGORY
