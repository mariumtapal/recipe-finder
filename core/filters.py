"""Hard safety / constraint filters. PURE CODE: the LLM is never involved here.

Design rule: when in doubt, BLOCK the recipe. A false alarm costs one lost
suggestion; a miss could put an allergen on someone's plate.

This is a STARTER list. It is deliberately conservative (e.g. "coconut milk"
is blocked for a dairy allergy) and certainly not exhaustive. Extend it, and
add a test for every term you add. Never present this as medical advice.

Kosher and halal: we can check INGREDIENTS (no pork, no shellfish, no meat with
dairy, no alcohol...). We cannot check certification or how meat was
slaughtered, so the UI must tell people to buy certified products.
"""
import re
from typing import Literal

from pydantic import BaseModel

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

# Pork and pork products. Some (bacon, sausage...) also come in beef/turkey/vegan
# versions; those are allowed by _excused() when the line says so.
_PORK = [
    "pork", "bacon", "ham", "prosciutto", "pancetta", "guanciale", "lard", "chorizo",
    "salami", "pepperoni", "sausage", "pork rind",
]
_PORK_STYLE = ["bacon", "ham", "sausage", "salami", "pepperoni", "chorizo"]  # can be non-pork
_MEAT = _PORK + [
    "chicken", "beef", "lamb", "turkey", "veal", "duck", "steak", "mince", "gelatin",
    "broth", "stock",  # stock/broth is usually meat-based -> block (conservative)
]
_FISH = ALLERGEN_TERMS["fish"] + ALLERGEN_TERMS["shellfish"]

# Kosher: always forbidden, whatever the meal type.
KOSHER_FORBIDDEN = _PORK + ALLERGEN_TERMS["shellfish"] + [
    "catfish", "eel", "shark", "swordfish", "monkfish", "sturgeon", "octopus",
    "rabbit", "frog", "blood", "gelatin",  # gelatin is usually pork/non-kosher unless certified
]
# Kosher meat side: meat and poultry (not fish, which is pareve).
KOSHER_MEAT = [
    "chicken", "beef", "lamb", "turkey", "veal", "duck", "steak", "mince", "broth", "stock",
]
KOSHER_DAIRY = ALLERGEN_TERMS["dairy"]
KosherStyle = Literal["meat", "dairy"]

# Halal: pork, alcohol, gelatin, blood. (Meat must also be halal-certified: not checkable.)
HALAL_FORBIDDEN = _PORK + [
    "gelatin", "blood", "wine", "beer", "rum", "brandy", "vodka", "whiskey", "whisky",
    "bourbon", "sake", "mirin", "sherry", "liqueur", "cognac", "tequila", "marsala",
    "champagne", "kirsch",
]

DIET_TERMS: dict[str, list[str]] = {
    "vegetarian": _MEAT + _FISH,
    "vegan": _MEAT + _FISH + ALLERGEN_TERMS["dairy"] + ALLERGEN_TERMS["egg"] + ["honey"],
    "pescatarian": _MEAT,
    "kosher": KOSHER_FORBIDDEN,  # plus the meat-with-dairy rule in find_conflict_details
    "halal": HALAL_FORBIDDEN,
}

# Phrases that contain a blocked word but are a DIFFERENT food, so they don't
# count for that word, for allergies and diets alike. Each one is tested in
# tests/test_filters.py. Only add a phrase if the food never contains the
# allergen by definition (e.g. NOT "oat flour": oats are often contaminated
# with wheat, so it needs a "gluten-free" label).
NOT_REALLY: dict[str, list[str]] = {
    # gluten family
    "flour": [
        "cassava flour", "rice flour", "brown rice flour", "coconut flour", "tapioca flour",
        "chickpea flour", "garbanzo bean flour", "garbanzo flour", "potato flour", "corn flour",
        "almond flour", "sorghum flour", "buckwheat flour", "arrowroot flour", "teff flour",
        "millet flour", "quinoa flour", "banana flour",
    ],
    "pasta": ["rice pasta", "chickpea pasta", "lentil pasta", "quinoa pasta", "corn pasta", "bean pasta"],
    "noodle": ["rice noodle", "glass noodle", "zucchini noodle", "kelp noodle", "shirataki noodle"],
    "spaghetti": ["spaghetti squash", "zucchini spaghetti"],
    "tortilla": ["corn tortilla"],
    # dairy family
    "milk": [
        "coconut milk", "almond milk", "oat milk", "soy milk", "soya milk", "rice milk",
        "cashew milk", "hemp milk", "pea milk", "flax milk",
    ],
    "cream": ["coconut cream", "cream of tartar", "cashew cream"],
    "butter": [
        "peanut butter", "almond butter", "cashew butter", "sunflower seed butter", "sunflower butter",
        "apple butter", "cocoa butter", "nut butter", "seed butter",
    ],
    # meat (stock/broth are blocked as "usually meat")
    "broth": ["vegetable broth", "veggie broth", "mushroom broth"],
    "stock": ["vegetable stock", "veggie stock", "mushroom stock"],
    # alcohol for halal: vinegar no longer contains alcohol; widely accepted
    "wine": ["wine vinegar"],
    "sherry": ["sherry vinegar"],
}

# Up to 3 DESCRIPTOR words between a label and the food, e.g.
# "gluten free 1:1 flour", "gluten-free all-purpose flour", "vegan shredded cheese".
# Only descriptors (never other foods or "and"), so "gluten-free bread and wheat
# flour" still counts the wheat.
_GAP_WORD = (
    r"(?:\d[\d:/.x-]*|1-to-1|all-purpose|all|purpose|multi-purpose|measure-for-measure|cup-for-cup"
    r"|baking|plain|self-rising|self-raising|organic|fine|white|brown|whole|shredded|grated|ground"
    r"|sliced|smoked|italian|salted|unsalted|sweetened|unsweetened|original|style|blend)"
)


def _gap(term: str) -> str:
    """Words allowed between a label and `term`: descriptors, plus words from the
    SAME food family ("vegan mozzarella cheese"), but never a different family
    ("vegan butter chicken" still counts the chicken)."""
    family = next((ts for ts in ALLERGEN_TERMS.values() if term in ts), None)
    if family is None and term in _MEAT:
        family = _MEAT
    alts = _GAP_WORD
    if family:
        alts = rf"(?:{_GAP_WORD}|{'|'.join(re.escape(w) for w in family if ' ' not in w)})"
    return rf"(?:\s+{alts}){{0,3}}"
# A plant-based / free-from word right before the term means it's a substitute.
_SUBSTITUTE_WORDS = (
    r"(?:vegan|vegetarian|plant[- ]based|meatless|meat[- ]free|veggie|dairy[- ]free|non[- ]dairy)"
)


class Conflict(BaseModel):
    """One reason a recipe doesn't fit, with the exact line that caused it."""
    kind: Literal["allergy", "diet", "avoid", "dislike", "kosher-mixing", "unverifiable"]
    value: str  # e.g. "peanut", "kosher", "cilantro"
    term: str  # the word we matched
    line: str  # the ingredient line (or recipe title) where it was found
    in_title_only: bool = False  # found in the title but no ingredient line: can't swap it

    @property
    def message(self) -> str:
        if self.kind == "unverifiable":
            return "no ingredient list found, so restrictions can't be verified"
        if self.kind == "kosher-mixing":
            return f"kosher: mixes meat and dairy ('{self.line.strip()}')"
        label = "dislike" if self.kind == "dislike" else f"{self.kind} '{self.value}'"
        return f"{label}: found '{self.term}' in '{self.line.strip()}'"

    @property
    def adaptable(self) -> bool:
        """Could an ingredient swap fix this? Not if there's nothing to swap."""
        return self.kind != "unverifiable" and not self.in_title_only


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


def _allergy_free_words(r: Restriction) -> set[str]:
    """Words that, followed by '-free', mean a line is safe for this allergy,
    e.g. 'dairy-free butter' or 'nut-free pesto' for a nut allergy."""
    key = r.value.strip().lower()
    families = set(ALIASES.get(key, [key]))
    words = {key} | families
    words |= {alias for alias, fams in ALIASES.items() if set(fams) & families}
    return words


def _excuse_patterns(term: str, r: Restriction) -> list[str]:
    """Regexes for safe-substitute phrases containing `term`.

    Kept deliberately narrow: allergies are only excused by an explicit
    '<allergen>-free' label; diets also accept plant-based words and, for
    pork-style products, a named non-pork meat ('turkey bacon').
    Avoid/dislike are never excused: the person doesn't want it in any form.
    """
    t = re.escape(term) + r"(?:e?s)?"
    if r.type not in ("allergy", "diet"):
        return []
    pats = [re.escape(p) + r"(?:e?s)?" for p in NOT_REALLY.get(term, [])]
    if r.type == "allergy":
        free = "|".join(re.escape(w) for w in _allergy_free_words(r))
        label = rf"(?:{free})[- ]free"
        pats.append(rf"{label}{_gap(term)}\s+{t}")  # "gluten-free all-purpose flour"
        pats.append(rf"{t}\s*[(,]\s*{label}\)?")  # "flour (gluten-free)", "flour, gluten free"
        return pats
    diet = r.value.strip().lower()
    pats.append(rf"{_SUBSTITUTE_WORDS}{_gap(term)}\s+{t}")
    if diet in ("kosher", "halal"):
        pats.append(rf"\b{diet}(?:[- ]certified)?\s+{t}")  # "kosher gelatin", "halal sausage"
        if term in _PORK_STYLE:
            pats.append(rf"\b(?:beef|chicken|turkey|lamb)\s+{t}")  # "turkey bacon"
    return pats


def _excused(line: str, term: str, r: Restriction) -> bool:
    """True if EVERY mention of `term` in `line` is part of a safe substitute.
    'butter (or vegan butter)' is still blocked: plain butter is on the line."""
    patterns = _excuse_patterns(term, r)
    if not patterns:
        return False
    remainder = line.lower()
    for p in patterns:
        remainder = re.sub(p, " ", remainder)
    return not contains_term(remainder, term)


def _hits(lines: list[str], terms: list[str], r: Restriction | None) -> list[tuple[str, str]]:
    """(line, term) for each line containing one of the terms (first term per line)."""
    out = []
    for line in lines:
        for term in terms:
            if contains_term(line, term) and not (r and _excused(line, term, r)):
                out.append((line, term))
                break
    return out


def find_conflict_details(
    recipe: Recipe, profile: UserProfile, kosher_style: KosherStyle | None = None
) -> list[Conflict]:
    """Every reason this recipe doesn't fit, one entry per offending line.

    kosher_style: if the person chose a meat or dairy meal, the other side's
    ingredients are conflicts. If not chosen, a recipe mixing both is a conflict.
    """
    if profile.restrictions and not recipe.ingredients:
        return [Conflict(kind="unverifiable", value="", term="", line="")]

    lines = [i.text for i in recipe.ingredients]
    title = recipe.title.lower()
    conflicts: list[Conflict] = []

    def add(kind, value, terms, r):
        line_hits = _hits(lines, terms, r)
        for line, term in line_hits:
            conflicts.append(Conflict(kind=kind, value=value, term=term, line=line))
        if not line_hits:
            for _, term in _hits([title], terms, r):
                conflicts.append(
                    Conflict(kind=kind, value=value, term=term, line=recipe.title, in_title_only=True)
                )

    for r in profile.restrictions:
        add(r.type, r.value, expand_terms(r), r)
        if r.type == "diet" and r.value.strip().lower() == "kosher":
            meat = _hits(lines, KOSHER_MEAT, r)
            dairy = _hits(lines, KOSHER_DAIRY, r)
            if kosher_style == "meat":
                conflicts += [Conflict(kind="diet", value="kosher (meat meal)", term=t, line=l) for l, t in dairy]
            elif kosher_style == "dairy":
                conflicts += [Conflict(kind="diet", value="kosher (dairy meal)", term=t, line=l) for l, t in meat]
            elif meat and dairy:
                conflicts += [
                    Conflict(kind="kosher-mixing", value="kosher", term=t, line=l) for l, t in meat + dairy
                ]

    for dislike in profile.dislikes:
        add("dislike", dislike, [dislike], None)

    return conflicts


def find_conflicts(
    recipe: Recipe, profile: UserProfile, kosher_style: KosherStyle | None = None
) -> list[str]:
    """Human-readable reasons this recipe is NOT OK for this profile. Empty = OK."""
    return [c.message for c in find_conflict_details(recipe, profile, kosher_style)]


def passes_filters(
    recipe: Recipe,
    profile: UserProfile,
    max_minutes: int,
    allow_unknown_time: bool = False,
) -> bool:
    return within_time(recipe, max_minutes, allow_unknown_time) and not find_conflicts(recipe, profile)
