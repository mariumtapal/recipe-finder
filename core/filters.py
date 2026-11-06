"""Hard safety / constraint filters. PURE CODE: the LLM is never involved here.

Design rule: when in doubt, BLOCK the recipe. A false alarm costs one lost
suggestion; a miss could put an allergen on someone's plate.

This is a STARTER list. It is deliberately conservative (e.g. "coconut milk"
is blocked for a dairy allergy) and certainly not exhaustive. Extend it, and
add a test for every term you add. Never present this as medical advice.
"""
from .models import Recipe, Restriction, UserProfile
from .textmatch import contains_term

# ---- allergen families: key -> words that indicate it (including hidden sources)
ALLERGEN_TERMS: dict[str, list[str]] = {
    "peanut": ["peanut", "groundnut", "arachis"],
    "tree nut": [
        "almond", "walnut", "pecan", "cashew", "pistachio", "hazelnut", "macadamia",
        "brazil nut", "pine nut", "chestnut", "marzipan", "praline", "nutella",
        "frangipane", "amaretto", "pesto", "tree nut",
    ],
    "dairy": [
        "milk", "butter", "cheese", "cream", "yogurt", "yoghurt", "ghee", "whey",
        "casein", "buttermilk", "parmesan", "mozzarella", "cheddar", "ricotta",
        "feta", "mascarpone", "custard", "ice cream", "paneer", "halloumi",
    ],
    "egg": ["egg", "mayonnaise", "mayo", "meringue", "aioli", "albumin"],
    "gluten": [
        "wheat", "flour", "bread", "breadcrumb", "panko", "pasta", "noodle", "couscous",
        "bulgur", "barley", "rye", "seitan", "soy sauce", "tortilla", "spaghetti",
        "macaroni", "semolina", "farro", "beer",
    ],
    "soy": ["soy", "soya", "tofu", "tempeh", "edamame", "miso", "tamari"],
    "fish": [
        "fish", "salmon", "cod", "tuna", "anchovy", "anchovies", "sardine", "trout",
        "tilapia", "halibut", "mackerel", "haddock", "bass", "fish sauce", "worcestershire",
    ],
    "shellfish": [
        "shrimp", "prawn", "crab", "lobster", "clam", "mussel", "oyster", "scallop",
        "crawfish", "crayfish", "squid", "calamari",
    ],
    "sesame": ["sesame", "tahini"],
}

# words people actually type -> which families they mean
ALIASES: dict[str, list[str]] = {k: [k] for k in ALLERGEN_TERMS}
ALIASES.update(
    {
        "peanuts": ["peanut"],
        "nut": ["peanut", "tree nut"],  # ambiguous, so block both
        "nuts": ["peanut", "tree nut"],
        "tree nuts": ["tree nut"],
        "milk": ["dairy"],
        "lactose": ["dairy"],
        "eggs": ["egg"],
        "wheat": ["gluten"],
        "soya": ["soy"],
        "seafood": ["fish", "shellfish"],
    }
)

_MEAT = [
    "chicken", "beef", "pork", "bacon", "ham", "lamb", "turkey", "sausage", "veal",
    "duck", "steak", "prosciutto", "salami", "pepperoni", "chorizo", "mince", "gelatin",
    "lard", "broth", "stock",  # stock/broth is usually meat-based -> block (conservative)
]
_FISH = ALLERGEN_TERMS["fish"] + ALLERGEN_TERMS["shellfish"]

DIET_TERMS: dict[str, list[str]] = {
    "vegetarian": _MEAT + _FISH,
    "vegan": _MEAT + _FISH + ALLERGEN_TERMS["dairy"] + ALLERGEN_TERMS["egg"] + ["honey"],
    "pescatarian": _MEAT,
}


def expand_terms(r: Restriction) -> list[str]:
    """Turn one restriction into the list of words to look for. Empty list means
    'we don't know how to enforce this' (see unsupported_restrictions)."""
    key = r.value.strip().lower()
    if r.type in ("allergy", "avoid"):
        if key in ALIASES:
            return [t for fam in ALIASES[key] for t in ALLERGEN_TERMS[fam]]
        return [key]  # unknown allergen/avoid item: match the word literally
    if r.type == "diet":
        return DIET_TERMS.get(key, [])
    return []


def unsupported_restrictions(profile: UserProfile) -> list[Restriction]:
    """Diets we can't enforce yet (e.g. 'keto'). The UI should warn about these."""
    return [r for r in profile.restrictions if r.type == "diet" and not expand_terms(r)]


def within_time(recipe: Recipe, max_minutes: int, allow_unknown: bool = False) -> bool:
    if recipe.total_minutes is None:
        return allow_unknown
    return recipe.total_minutes <= max_minutes


def find_conflicts(recipe: Recipe, profile: UserProfile) -> list[str]:
    """Human-readable reasons this recipe is NOT OK for this profile. Empty = OK."""
    texts = [i.text for i in recipe.ingredients] + [recipe.title.lower()]
    conflicts: list[str] = []

    if profile.restrictions and not recipe.ingredients:
        return ["no ingredient list found, so restrictions can't be verified"]

    for r in profile.restrictions:
        for term in expand_terms(r):
            hit = next((t for t in texts if contains_term(t, term)), None)
            if hit:
                conflicts.append(f"{r.type} '{r.value}': found '{term}' in '{hit.strip()}'")
                break

    for dislike in profile.dislikes:
        hit = next((t for t in texts if contains_term(t, dislike)), None)
        if hit:
            conflicts.append(f"dislike '{dislike}': found in '{hit.strip()}'")

    return conflicts


def passes_filters(
    recipe: Recipe,
    profile: UserProfile,
    max_minutes: int,
    allow_unknown_time: bool = False,
) -> bool:
    return within_time(recipe, max_minutes, allow_unknown_time) and not find_conflicts(recipe, profile)
