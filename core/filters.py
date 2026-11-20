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
        # pasta shapes (recipes rarely say "pasta" next to them)
        "linguine", "fettuccine", "fettucine", "penne", "rigatoni", "fusilli", "farfalle", "orzo",
        "lasagna", "lasagne", "ravioli", "tortellini", "gnocchi", "capellini", "angel hair",
        "vermicelli", "bucatini", "orecchiette", "ziti", "cavatappi", "rotini", "pappardelle",
        "tagliatelle", "conchiglie", "shells", "elbows", "udon", "ramen", "soba", "lo mein",
        # grains and wheat varieties
        "spelt", "kamut", "triticale", "einkorn", "emmer", "durum", "farina", "malt",
        # baked goods and doughs
        "cracker", "crouton", "pita", "naan", "bagel", "bun", "roll", "brioche", "croissant",
        "biscuit", "pastry", "phyllo", "filo", "pie crust", "pizza dough", "dough", "stuffing",
        "matzo", "pretzel", "graham", "wonton", "dumpling", "pierogi", "batter", "cake", "cookie",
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

# Words that name a KIND OF DISH, not an ingredient. In a recipe title they say what
# was made ("Oreo Cake"), so the ingredient lines decide whether it has gluten; as an
# ingredient line ("1 store-bought pie crust") they are still checked.
DISH_WORDS = {
    "cake", "cookie", "bread", "pasta", "noodle", "dumpling", "pastry", "pie crust", "roll",
    "bun", "biscuit", "cracker", "pretzel", "stuffing", "lasagna", "lasagne", "ravioli",
    "tortellini", "gnocchi", "pizza dough", "dough", "batter", "crouton", "wonton", "pierogi",
}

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
    "pasta": [
        "rice pasta", "chickpea pasta", "lentil pasta", "quinoa pasta", "corn pasta", "bean pasta",
        # cooking water comes from the pasta, which is checked on its own line
        "pasta water", "pasta cooking water",
    ],
    "noodle": ["rice noodle", "glass noodle", "zucchini noodle", "kelp noodle", "shirataki noodle"],
    "vermicelli": ["rice vermicelli"],
    "cracker": ["rice cracker"],
    "cake": ["rice cake"],
    "roll": ["rice paper roll"],
    "shells": ["taco shells", "corn taco shells"],  # hard taco shells are corn
    "spaghetti": ["spaghetti squash", "zucchini spaghetti", "spaghetti water", "spaghetti cooking water"],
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

# Pasta made from naturally gluten-free bases: "brown rice spaghetti", "chickpea penne".
_GF_PASTA_BASES = ("rice", "chickpea", "lentil", "quinoa", "corn", "bean")
_PASTA_WORDS = (
    "pasta", "spaghetti", "noodle", "linguine", "fettuccine", "penne", "rigatoni", "fusilli",
    "farfalle", "macaroni", "elbows", "shells", "rotini", "lasagna", "ziti", "capellini",
)
for _shape in _PASTA_WORDS:
    NOT_REALLY.setdefault(_shape, [])
    NOT_REALLY[_shape] += [f"{base} {_shape}" for base in _GF_PASTA_BASES if f"{base} {_shape}" not in NOT_REALLY[_shape]]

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
    kind: Literal["allergy", "diet", "avoid", "dislike", "kosher-mixing", "unverifiable", "choose-option"]
    value: str  # e.g. "peanut", "kosher", "cilantro"
    term: str  # the word we matched
    line: str  # the ingredient line (or recipe title) where it was found
    in_title_only: bool = False  # found in the title but no ingredient line: can't swap it

    @property
    def message(self) -> str:
        if self.kind == "unverifiable":
            return "no ingredient list found, so restrictions can't be verified"
        if self.kind == "choose-option":
            return f"{self.value}: use the {self.value} option in '{self.line.strip()}'"
        if self.kind == "kosher-mixing":
            return f"kosher: mixes meat and dairy ('{self.line.strip()}')"
        label = "dislike" if self.kind == "dislike" else f"{self.kind} '{self.value}'"
        return f"{label}: found '{self.term}' in '{self.line.strip()}'"

    @property
    def hard(self) -> bool:
        """Hard conflicts remove a recipe. Dislikes are soft: the recipe is still
        shown (ranked lower, labelled) and the user can swap the ingredient."""
        return self.kind not in ("dislike", "choose-option")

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
        # The label covers the ingredient NAME after it, up to 4 words: "gluten-free Oreo
        # sandwich cookies". It never reaches past "and"/"or"/"with"/"plus" or a comma,
        # so "gluten-free bread and wheat flour" still counts the wheat.
        name_words = r"(?:\s+(?!(?:and|or|with|plus|&)\b)[a-z0-9'’:/%.-]+){0,4}?"
        pats.append(rf"{label}{name_words}\s+{t}")
        pats.append(rf"{t}\s*[(,]\s*{label}\s*(?:\)|,|$)")  # "flour (gluten-free)", "flour, gluten free"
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


def _title_has_label(title: str, r: Restriction) -> bool:
    """The title itself says the recipe fits: "Gluten-Free ...", "Vegan ...", "Kosher ..."."""
    t = title.lower()
    if r.type == "allergy":
        return any(re.search(rf"\b{re.escape(w)}[- ]free\b", t) for w in _allergy_free_words(r))
    if r.type == "diet":
        return bool(re.search(_SUBSTITUTE_WORDS, t) or re.search(rf"\b{re.escape(r.value.strip().lower())}\b", t))
    return False


def _alternatives(line: str) -> list[str]:
    """Split "A or B" choices in an ingredient line.

    "1 cup vegetable or chicken broth" -> ["1 cup vegetable", "chicken broth",
    "1 cup vegetable broth"]: a short first choice also gets the last choice's
    final word, so "vegetable" is read as "vegetable broth".
    """
    parts = [p.strip(" ,()") for p in re.split(r"\bor\b", line.lower())]
    if len(parts) < 2:
        return []
    tail = parts[-1].split()[-1] if parts[-1].split() else ""
    alts = list(parts)
    alts += [f"{p} {tail}" for p in parts[:-1] if tail and not p.endswith(tail)]
    return alts


def _has_safe_alternative(line: str, terms: list[str], r: Restriction) -> bool:
    """True if one of the line's "or" choices is CLEARLY safe: it has a label or
    known-safe phrase ("gluten-free", "vegetable broth"), not just a different
    word. "butter or margarine" stays blocked (margarine can contain dairy)."""
    if r.type == "allergy":
        free = "|".join(re.escape(w) for w in _allergy_free_words(r))
        if re.search(rf"\([^)]*\b(?:{free})[- ]free\b", line.lower()):
            return True  # "pasta (gluten-free if you want)", "Oreo cookies (use gluten-free Oreos)"
    for alt in _alternatives(line):
        if _hits([alt], terms, r):
            continue
        excused_term = any(contains_term(alt, t) and _excused(alt, t, r) for t in terms)
        labelled = r.type == "allergy" and any(
            re.search(rf"\b{re.escape(w)}[- ]free\b", alt) for w in _allergy_free_words(r)
        )
        if r.type == "diet" and re.search(_SUBSTITUTE_WORDS, alt):
            labelled = True
        if excused_term or labelled:
            return True
    return False


def _only_negated(line: str, term: str) -> bool:
    """True if every mention of `term` says it's ABSENT: "Garlic-Free Pesto",
    "No Garlic Pesto", "sauce (without peanuts)", "nut free"."""
    t = re.escape(term) + r"(?:e?s)?"
    remainder = re.sub(rf"\b(?:no|without|minus)\s+{t}|{t}[- ]free\b|{t}-less\b", " ", line.lower())
    return not contains_term(remainder, term)


def _hits(lines: list[str], terms: list[str], r: Restriction | None) -> list[tuple[str, str]]:
    """(line, term) for each line containing one of the terms (first term per line)."""
    out = []
    for line in lines:
        for term in terms:
            if not contains_term(line, term) or _only_negated(line, term):
                continue
            if r and _excused(line, term, r):
                continue
            out.append((line, term))
            break
    return out


def find_conflict_details(
    recipe: Recipe,
    profile: UserProfile,
    kosher_style: KosherStyle | None = None,
    dislike_terms: dict[str, list[str]] | None = None,
    dislike_exceptions: dict[str, list[str]] | None = None,
) -> list[Conflict]:
    """Every reason this recipe doesn't fit, one entry per offending line.

    kosher_style: if the person chose a meat or dairy meal, the other side's
    ingredients are conflicts. If not chosen, a recipe mixing both is a conflict.
    dislike_terms: {dislike: words} from core/preferences.py (e.g. "spicy food" ->
    jalapeño, cayenne...). Matching stays plain code; without it a dislike matches
    its own words only. Dislikes are soft, so this never hides a recipe.
    dislike_exceptions: {dislike: phrases that are OK}, e.g. "avocado oil" for an
    avocado dislike; a mention inside such a phrase doesn't count.
    """
    if profile.restrictions and not recipe.ingredients:
        return [Conflict(kind="unverifiable", value="", term="", line="")]

    lines = [i.text for i in recipe.ingredients]
    title = recipe.title.lower()
    conflicts: list[Conflict] = []

    def add(kind, value, terms, r):
        line_hits = _hits(lines, terms, r)
        for line, term in line_hits:
            if r and _has_safe_alternative(line, terms, r):
                # "spaghetti (regular or gluten-free)": fine, but remind the cook
                label = f"{value}-free" if r.type == "allergy" else value
                conflicts.append(Conflict(kind="choose-option", value=label, term=term, line=line))
            else:
                conflicts.append(Conflict(kind=kind, value=value, term=term, line=line))
        if not line_hits:
            for _, term in _hits([title], terms, r):
                if r and any(contains_term(l, term) and _excused(l, term, r) for l in lines):
                    continue  # "Gluten Free Spaghetti" whose ingredient is gluten-free spaghetti
                if r and _title_has_label(recipe.title, r):
                    continue  # "Gluten Free Lemon Chicken Pasta": the ingredient lines are still checked
                if term in DISH_WORDS:
                    continue  # "Oreo Cake": "cake" names the dish; its ingredient lines decide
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
        ok_phrases = (dislike_exceptions or {}).get(dislike, [])
        terms = (dislike_terms or {}).get(dislike) or [dislike]
        if not ok_phrases:
            add("dislike", dislike, terms, None)
            continue
        for line, term in _hits(lines, terms, None):
            remainder = line.lower()
            for phrase in ok_phrases:
                remainder = remainder.replace(phrase.lower(), " ")
            if contains_term(remainder, term):  # a mention outside the OK phrase
                conflicts.append(Conflict(kind="dislike", value=dislike, term=term, line=line))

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
    """Time limit + hard conflicts (allergies, diets, avoid). Dislikes don't block."""
    hard = [c for c in find_conflict_details(recipe, profile) if c.hard]
    return within_time(recipe, max_minutes, allow_unknown_time) and not hard
