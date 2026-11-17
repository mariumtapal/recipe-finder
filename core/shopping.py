"""Shopping list logic: merge duplicates, convert units, subtract the pantry, group.

Pure code, no LLM and no Streamlit. It parses the raw ingredient line itself
("1 1/2 cups flour, sifted"), so it works even though recipe lines usually
arrive without parsed quantities.

Pipeline: parse each line -> merge same ingredient (summing in a base unit, so
2 tbsp + 1 tsp is one line) -> subtract pantry quantities -> group by category.
"""
import re
from dataclasses import dataclass, field

from pydantic import BaseModel, Field

from .models import PantryItem, Recipe, ShoppingItem
from .ranking import pantry_covers

# ------------------------------------------------------------------ units
# unit -> (dimension, size in the base unit). Base: millilitres for volume, grams for mass.
_VOLUME = {
    "tsp": 4.92892, "tbsp": 14.7868, "cup": 236.588, "fl oz": 29.5735,
    "pint": 473.176, "quart": 946.353, "gallon": 3785.41, "ml": 1.0, "l": 1000.0,
}
_MASS = {"g": 1.0, "kg": 1000.0, "oz": 28.3495, "lb": 453.592}
_COUNT = {
    "clove", "can", "package", "bunch", "slice", "piece", "pinch", "dash", "stick",
    "head", "sprig", "stalk", "jar", "bottle", "bag", "box", "fillet", "ear", "leaf",
}

_ALIASES = {
    "teaspoon": "tsp", "teaspoons": "tsp", "tsps": "tsp", "t": "tsp",
    "tablespoon": "tbsp", "tablespoons": "tbsp", "tbsps": "tbsp", "tbs": "tbsp", "tbl": "tbsp",
    "cups": "cup", "c": "cup", "pints": "pint", "pt": "pint", "quarts": "quart", "qt": "quart",
    "gallons": "gallon", "gal": "gallon", "milliliter": "ml", "milliliters": "ml", "millilitre": "ml",
    "millilitres": "ml", "liter": "l", "liters": "l", "litre": "l", "litres": "l",
    "gram": "g", "grams": "g", "gr": "g", "kilogram": "kg", "kilograms": "kg",
    "ounce": "oz", "ounces": "oz", "pound": "lb", "pounds": "lb", "lbs": "lb",
    "fluid ounce": "fl oz", "fluid ounces": "fl oz", "fl. oz": "fl oz",
}

_FRACTIONS = {"½": "1/2", "¼": "1/4", "¾": "3/4", "⅓": "1/3", "⅔": "2/3", "⅛": "1/8", "⅜": "3/8"}

# Words that describe preparation or size, not the thing to buy.
_NOISE = {
    "chopped", "minced", "diced", "sliced", "grated", "shredded", "crushed", "peeled", "melted",
    "softened", "sifted", "fresh", "freshly", "large", "small", "medium", "finely", "roughly",
    "thinly", "packed", "heaping", "level", "optional", "divided", "ground", "boneless", "skinless",
    "cooked", "uncooked", "whole", "extra", "about", "of", "a", "an", "the", "to", "taste", "for",
    "serving", "plus", "more", "as", "needed", "cubed", "halved", "trimmed", "rinsed", "drained",
    # Kinds of the same thing you'd buy as one item: "extra-virgin olive oil" = "olive oil",
    # "unsalted butter" = "butter". (Words that change the product, like "powder", stay.)
    "extra-virgin", "virgin", "unsalted", "salted", "kosher", "sea", "table", "granulated",
    "pure", "organic", "all-purpose", "plain", "low-sodium", "reduced-sodium",
}


def _unit_key(unit: str | None) -> str | None:
    """Canonical unit name, or None if it isn't a unit we know."""
    if not unit:
        return None
    u = unit.strip().lower().rstrip(".")
    u = _ALIASES.get(u, u)
    if u in _VOLUME or u in _MASS:
        return u
    singular = u[:-1] if u.endswith("s") else u
    return singular if singular in _COUNT else None


def _dimension(unit: str | None) -> tuple:
    """What a quantity measures; only the same dimension can be added."""
    if unit in _VOLUME:
        return ("volume",)
    if unit in _MASS:
        return ("mass",)
    return ("count", unit)  # unit None = "each" (2 onions)


def _to_base(qty: float, unit: str | None) -> float:
    return qty * (_VOLUME.get(unit) or _MASS.get(unit) or 1.0)


# ---------------------------------------------------------------- parsing
@dataclass
class ParsedLine:
    name: str
    quantity: float | None = None
    unit: str | None = None  # canonical, or None


_QTY = re.compile(
    r"^\s*(\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?)"  # 1 1/2 | 1/2 | 2 | 2.5
    r"(?:\s*(?:-|–|to)\s*(\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?))?"  # optional range: -3, to 3
)


def _number(text: str) -> float:
    total = 0.0
    for part in text.split():
        if "/" in part:
            a, b = part.split("/")
            total += float(a) / float(b)
        else:
            total += float(part)
    return total


def _singular(word: str) -> str:
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith(("oes", "ches", "shes")):
        return word[:-2]
    if word.endswith("s") and not word.endswith(("ss", "us", "is")) and len(word) > 3:
        return word[:-1]
    return word


def clean_name(text: str) -> str:
    """'Fresh garlic cloves, minced' -> 'garlic cloves'. Drops preparation words."""
    text = re.sub(r"\([^)]*\)", " ", text.lower()).split(",")[0]
    words = [w for w in re.findall(r"[a-z]+(?:-[a-z]+)*", text) if w not in _NOISE]
    if words:
        words[-1] = _singular(words[-1])
    return " ".join(words)


def parse_line(raw: str) -> ParsedLine:
    """Split a raw ingredient line into quantity, unit and a clean name."""
    text = raw.strip()
    for sym, frac in _FRACTIONS.items():
        text = re.sub(rf"(\d)\s*{sym}", rf"\1 {frac}", text).replace(sym, frac)
    text = re.sub(r"\([^)]*\)", " ", text)  # "(14 oz)" would confuse the unit
    m = _QTY.match(text)
    if not m:
        return ParsedLine(name=clean_name(text))
    qty = _number(m.group(2) or m.group(1))  # a range ("2-3") buys the larger number
    rest = text[m.end():].strip()
    unit = None
    two = re.match(r"(fl\.?\s*oz\.?|fluid ounces?)\b", rest, re.I)
    if two:
        unit, rest = "fl oz", rest[two.end():]
    else:
        first = re.match(r"([A-Za-z]+\.?)", rest)
        if first and _unit_key(first.group(1)):
            unit, rest = _unit_key(first.group(1)), rest[first.end():]
    name = clean_name(rest)
    return ParsedLine(name=name or clean_name(raw), quantity=qty, unit=unit)


def _parse_item(name: str, quantity: float | None, unit: str | None) -> ParsedLine:
    """A stored item: use its quantity if it has one, otherwise parse the text."""
    if quantity is None:
        return parse_line(name)
    return ParsedLine(name=clean_name(name), quantity=quantity, unit=_unit_key(unit))


# ---------------------------------------------------------------- merging
@dataclass
class _Entry:
    name: str
    dim: tuple
    base: float | None  # total in base units, None if no quantity given
    units: dict[str, float] = field(default_factory=dict)  # recipe unit -> amount in base units
    ids: list[int] = field(default_factory=list)
    checked: bool = True
    recipe_urls: list[str] = field(default_factory=list)


def _merge(parsed: list[tuple[ParsedLine, int | None, bool, str | None]]) -> list[_Entry]:
    """Combine lines for the same ingredient. Tuple: (line, row id, checked, recipe url)."""
    merged: dict[tuple, _Entry] = {}
    for line, row_id, checked, url in parsed:
        if not line.name:
            continue
        dim = _dimension(line.unit)
        e = merged.get((line.name, dim))
        if e is None:
            e = merged[(line.name, dim)] = _Entry(name=line.name, dim=dim, base=None)
        if line.quantity is not None:
            amount = _to_base(line.quantity, line.unit)
            e.base = (e.base or 0.0) + amount
            if line.unit:
                e.units[line.unit] = e.units.get(line.unit, 0.0) + amount
        if row_id is not None:
            e.ids.append(row_id)
        e.checked = e.checked and checked
        if url and url not in e.recipe_urls:
            e.recipe_urls.append(url)
    return list(merged.values())


def _pretty(e: _Entry) -> tuple[float | None, str | None]:
    """Show the total in the unit the RECIPES used (cups stay cups, never ml).

    If one unit was used, that's it. If several were (2 tbsp + 1 tsp), use the one
    that made up most of the amount."""
    if e.base is None:
        return None, None
    if not e.units:  # counted things: "3 onions" has no unit
        return round(e.base, 2), None
    unit = max(e.units, key=lambda u: e.units[u])
    return round(e.base / (_VOLUME.get(unit) or _MASS.get(unit) or 1.0), 2), unit


def _subtract_pantry(entries: list[_Entry], pantry: list[PantryItem]) -> list[_Entry]:
    """Drop what the pantry already covers; shrink what it partly covers.

    Same rules as the rest of the app for what counts as "the same item"
    (ranking.pantry_covers). If the pantry has no amount, or an amount in a
    unit we can't compare (cloves vs grams), we assume you have enough."""
    out = []
    for e in entries:
        matches = [p for p in pantry if pantry_covers(e.name, p.name)]
        if not matches:
            out.append(e)
            continue
        if e.base is None:
            continue  # "salt, to taste" and you have salt
        have, comparable = 0.0, False
        for p in matches:
            u = _unit_key(p.unit)
            if p.quantity is not None and _dimension(u) == e.dim:
                have += _to_base(p.quantity, u)
                comparable = True
        if not comparable:
            continue  # pantry says you have it, no amount to compare
        left = e.base - have
        if left > 0.01:
            e.base = left
            out.append(e)
    return out


# -------------------------------------------------------------- categories
CATEGORY_ORDER = [
    "Produce", "Meat & seafood", "Dairy & eggs", "Spices & seasonings", "Pantry", "Other",
]
# Checked in this order, so "garlic powder" is a spice and "peanut butter" is pantry.
_CATEGORY_WORDS: list[tuple[str, set[str]]] = [
    ("Produce", {"bell", "jalapeno"}),  # before "pepper" below, which means the spice
    ("Spices & seasonings", {
        "salt", "pepper", "cumin", "paprika", "oregano", "thyme", "cinnamon", "nutmeg", "powder",
        "seasoning", "spice", "turmeric", "cayenne", "chili", "coriander", "cardamom",
        "bay", "rosemary", "sage", "vanilla", "saffron",
    }),
    ("Pantry", {
        "flour", "sugar", "rice", "pasta", "noodle", "oil", "vinegar", "sauce", "broth", "stock",
        "bean", "lentil", "chickpea", "oat", "oatmeal", "cereal", "honey", "syrup", "cocoa",
        "chocolate", "peanut", "almond", "walnut", "pecan", "nut", "yeast", "baking", "cornstarch",
        "breadcrumb", "bread", "tortilla", "cracker", "can", "tomato paste", "ketchup", "mustard",
        "mayonnaise", "soy", "coconut", "jam", "tahini", "stuffing", "quinoa", "couscous",
    }),
    ("Dairy & eggs", {
        "milk", "butter", "cheese", "cream", "yogurt", "egg", "parmesan", "mozzarella", "cheddar",
        "ricotta", "feta", "sour", "ghee",
    }),
    ("Meat & seafood", {
        "chicken", "beef", "pork", "turkey", "bacon", "sausage", "ham", "lamb", "steak", "salmon",
        "shrimp", "fish", "tuna", "cod", "crab", "lobster", "scallop", "prawn", "tilapia", "mince",
    }),
    ("Produce", {
        "onion", "garlic", "tomato", "potato", "carrot", "celery", "pepper", "lettuce", "spinach",
        "kale", "cucumber", "zucchini", "broccoli", "cauliflower", "mushroom", "lemon", "lime",
        "apple", "banana", "berry", "strawberry", "blueberry", "orange", "avocado", "ginger",
        "cilantro", "parsley", "basil", "mint", "scallion", "shallot", "leek", "cabbage", "corn",
        "pea", "squash", "pumpkin", "eggplant", "herb", "chive", "dill", "fruit", "vegetable",
        "jalapeno", "radish", "beet", "asparagus", "grape", "peach", "pear", "mango", "pineapple",
    }),
]


def category_for(name: str) -> str:
    """Store-aisle group for an ingredient name (keyword rules; first match wins)."""
    words = {_singular(w) for w in re.findall(r"[a-z]+", name.lower())}
    for cat, keywords in _CATEGORY_WORDS:
        if words & keywords:
            return cat
    return "Other"


def group_by_category(lines: "list[ShoppingLine]") -> list[tuple[str, "list[ShoppingLine]"]]:
    """[(category, lines)] in a sensible store order, skipping empty groups."""
    groups = [(c, [ln for ln in lines if ln.category == c]) for c in CATEGORY_ORDER]
    return [(c, ls) for c, ls in groups if ls]


# ------------------------------------------------------------- public API
class ShoppingLine(BaseModel):
    """One merged line for display. ids = the stored rows it stands for."""
    name: str
    quantity: float | None = None
    unit: str | None = None
    category: str = "Other"
    ids: list[int] = Field(default_factory=list)
    checked: bool = False
    recipe_urls: list[str] = Field(default_factory=list)

    @property
    def label(self) -> str:
        amount = f"{self.quantity:g}" + (f" {self.unit}" if self.unit else "") if self.quantity else ""
        return f"{amount} {self.name}".strip()


def _to_lines(entries: list[_Entry]) -> list[ShoppingLine]:
    lines = []
    for e in entries:
        qty, unit = _pretty(e)
        lines.append(ShoppingLine(
            name=e.name, quantity=qty, unit=unit, category=category_for(e.name),
            ids=e.ids, checked=e.checked, recipe_urls=e.recipe_urls,
        ))
    return sorted(lines, key=lambda ln: (ln.checked, ln.name))


def merge_shopping_items(items: list[ShoppingItem], pantry: list[PantryItem]) -> list[ShoppingLine]:
    """Stored list rows -> merged, pantry-adjusted lines (what the Shopping page shows)."""
    parsed = [
        (_parse_item(i.name, i.quantity, i.unit), i.id, i.checked, i.recipe_url) for i in items
    ]
    return _to_lines(_subtract_pantry(_merge(parsed), pantry))


def build_shopping_list(recipes: list[Recipe], pantry: list[PantryItem]) -> list[ShoppingItem]:
    """Everything needed to cook these recipes, minus what the pantry already has."""
    parsed = [
        (_parse_item(ing.name or ing.raw, ing.quantity, ing.unit) if ing.quantity is not None
         else parse_line(ing.raw), None, False, r.url)
        for r in recipes for ing in r.ingredients
    ]
    return [
        ShoppingItem(name=ln.name, quantity=ln.quantity, unit=ln.unit, recipe_url=ln.recipe_urls[0] if ln.recipe_urls else None)
        for ln in _to_lines(_subtract_pantry(_merge(parsed), pantry))
    ]
