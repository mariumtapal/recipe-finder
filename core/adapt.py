"""AI recipe adaptation: make a recipe fit a diet or allergy by swapping ingredients.

Flow (two LLM calls per recipe, only when the user asks):
  1. conflicts_for()   - CODE finds the lines that must change (filters.py).
  2. suggest_swaps()   - LLM offers 2-3 replacements per line; CODE drops any
                         option that itself breaks a restriction and always
                         adds "Leave it out".
  3. (user picks one option per line in the UI)
  4. build_adapted()   - LLM writes the adjusted ingredient list (amounts) and
                         cooking notes; CODE re-checks the whole result with the
                         same filters. Anything still conflicting is reported and
                         the card is marked blocked.

The AI suggests; plain code makes the final safety decision.

Copyright: like the rest of the app, we never reproduce the source's steps. The
result is a "swap card" (ingredients, what changed, short cooking notes) that the
user follows next to the original recipe page.
"""
import hashlib
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from . import filters, llm, preferences
from .filters import Conflict, KosherStyle
from .models import Ingredient, Recipe, UserProfile

LEAVE_OUT = "Leave it out"
MAX_OPTIONS = 3


# ------------------------------------------------------------------ models
class SwapOption(BaseModel):
    ingredient: str  # a full ingredient line with amount, e.g. "1 can (400 g) chickpeas, drained"
    note: str = ""  # why / how it differs, e.g. "add in the last 5 minutes"


class SwapChoice(BaseModel):
    """One line that has to change, and what it could become."""
    original: str
    reason: str
    options: list[SwapOption]


class AdaptedRecipe(BaseModel):
    title: str
    url: str
    ingredients: list[str]
    changes: list[str] = Field(default_factory=list)
    cooking_notes: list[str] = Field(default_factory=list)
    total_minutes: int | None = None
    safety_notes: list[str] = Field(default_factory=list)  # added by code, not the LLM
    still_conflicts: list[str] = Field(default_factory=list)  # non-empty = blocked

    @property
    def blocked(self) -> bool:
        return bool(self.still_conflicts)

    def as_recipe(self) -> Recipe:
        """This adapted version as its own Recipe, so it can be rated and saved.

        Its url is the original page plus "#nibble-adapted-<id>": the link still opens
        the original recipe, but rating the adaptation never overwrites the original,
        and two different adaptations of one recipe are saved separately."""
        digest = hashlib.sha1("\n".join(self.ingredients).encode()).hexdigest()[:8]
        base = self.url.split("#", 1)[0]
        return Recipe(
            url=f"{base}#nibble-adapted-{digest}",
            title=self.title,
            total_minutes=self.total_minutes,
            source_site=urlparse(base).netloc.removeprefix("www.") or None,
            ingredients=[Ingredient(raw=line) for line in self.ingredients],
        )

    def notes_text(self) -> str:
        """The AI's changes and cooking notes, kept with the rating so Favorites can show
        how to cook it (the original page still has the steps)."""
        parts = []
        if self.changes:
            parts.append("What changed: " + "; ".join(self.changes))
        if self.cooking_notes:
            parts.append("Cooking notes: " + "; ".join(self.cooking_notes))
        return "\n".join(parts)


# What we ask the LLM for (validated with Pydantic).
class _LineOptions(BaseModel):
    line_number: int
    options: list[SwapOption] = Field(default_factory=list)


class _SwapReply(BaseModel):
    swaps: list[_LineOptions]


class _AdaptReply(BaseModel):
    ingredients: list[str] = Field(min_length=1)
    changes: list[str] = Field(default_factory=list)
    cooking_notes: list[str] = Field(default_factory=list)
    total_minutes: int | None = None


# ------------------------------------------------------------------ helpers
def _has_kosher(profile: UserProfile) -> bool:
    return any(r.type == "diet" and r.value.strip().lower() == "kosher" for r in profile.restrictions)


def needs_kosher_style(recipe: Recipe, profile: UserProfile) -> bool:
    """Ask "meat or dairy meal?" when keeping kosher and the recipe has meat,
    pork-type products or dairy (a swap could otherwise create a meat+dairy mix)."""
    if not _has_kosher(profile):
        return False
    meat_like = filters.KOSHER_MEAT + filters.KOSHER_FORBIDDEN
    return any(
        filters.contains_term(i.text, t)
        for i in recipe.ingredients
        for t in meat_like + filters.KOSHER_DAIRY
    )


def _details(recipe: Recipe, profile: UserProfile, kosher_style: KosherStyle | None) -> list[Conflict]:
    """filters.find_conflict_details with the expanded dislike words (cache only, no AI call)."""
    return filters.find_conflict_details(
        recipe,
        profile,
        kosher_style,
        dislike_terms=preferences.cached_terms(profile.dislikes),
        dislike_exceptions=preferences.cached_exceptions(profile.dislikes),
    )


def conflicts_for(
    recipe: Recipe, profile: UserProfile, kosher_style: KosherStyle | None = None
) -> list[Conflict]:
    """The ingredient lines that must change (pure code). Title-only mentions
    ("Cilantro Lime Rice" with no cilantro line) have nothing to swap."""
    return [
        c for c in _details(recipe, profile, kosher_style) if not c.in_title_only
    ]


def _describe_profile(profile: UserProfile, kosher_style: KosherStyle | None) -> str:
    parts = [f"{r.type}: {r.value}" for r in profile.restrictions]
    if profile.dislikes:
        parts.append("dislikes: " + ", ".join(profile.dislikes))
    if kosher_style:
        parts.append(f"this must be a kosher {kosher_style} meal (no {'dairy' if kosher_style == 'meat' else 'meat'})")
    return "; ".join(parts) or "none"


def _option_is_safe(option: str, profile: UserProfile, kosher_style: KosherStyle | None) -> bool:
    probe = Recipe(url="about:option", title="", ingredients=[Ingredient(raw=option)])
    return not _details(probe, profile, kosher_style)


def _reasons_by_line(conflicts: list[Conflict]) -> dict[str, list[str]]:
    """Unique offending lines, in recipe order, with every reason for each."""
    out: dict[str, list[str]] = {}
    for c in conflicts:
        out.setdefault(c.line, []).append(c.message)
    return out


# ------------------------------------------------------------------ step 2
_SWAP_PROMPT = """You help adapt a recipe to someone's dietary needs by swapping ingredients.

Recipe: {title}
All ingredients:
{all_lines}

The person's needs: {needs}

These lines must be replaced (number: line  -> why):
{bad_lines}

For EACH numbered line, give up to {k} good replacement options, best first.
- Each option is ONE full ingredient line with an amount that suits the recipe
  (e.g. "1 can (400 g) chickpeas, drained and rinsed").
- Options must fully respect the person's needs. Label substitutes clearly
  ("dairy-free butter", "vegan sausage", "turkey bacon", "kosher beef fry").
- Each note says in under 15 words how it changes cooking or flavor.
- Do not write recipe steps."""


def suggest_swaps(
    recipe: Recipe, profile: UserProfile, kosher_style: KosherStyle | None = None
) -> list[SwapChoice]:
    """One LLM call: replacement options for every line that must change.
    Raises llm.LLMError if the AI is unavailable (the UI shows a friendly message)."""
    reasons = _reasons_by_line(conflicts_for(recipe, profile, kosher_style))
    if not reasons:
        return []
    lines = list(reasons)
    prompt = _SWAP_PROMPT.format(
        title=recipe.title,
        all_lines="\n".join(f"- {i.raw}" for i in recipe.ingredients),
        needs=_describe_profile(profile, kosher_style),
        bad_lines="\n".join(f"{n}: {line}  -> {'; '.join(reasons[line])}" for n, line in enumerate(lines, 1)),
        k=MAX_OPTIONS,
    )
    reply = llm.chat_json([{"role": "user", "content": prompt}], _SwapReply)
    by_number = {s.line_number: s.options for s in reply.swaps}

    choices = []
    for n, line in enumerate(lines, 1):
        safe = [o for o in by_number.get(n, []) if o.ingredient.strip() and _option_is_safe(o.ingredient, profile, kosher_style)]
        choices.append(
            SwapChoice(
                original=line,
                reason="; ".join(reasons[line]),
                options=safe[:MAX_OPTIONS] + [SwapOption(ingredient=LEAVE_OUT, note="Skip this ingredient")],
            )
        )
    return choices


# ------------------------------------------------------------------ step 4
_ADAPT_PROMPT = """Adapt this recipe's ingredient list using the swaps the person chose.

Recipe: {title} (originally about {minutes} minutes)
Original ingredients:
{all_lines}

Chosen swaps:
{swaps}

The person's needs: {needs}

Return:
- ingredients: the full new ingredient list. Apply each swap; keep every other line
  as it was unless an amount must change because of a swap (say so in changes).
- changes: one short line per change, e.g. "Chicken -> 1 can chickpeas (no browning needed)".
- cooking_notes: up to 4 short tips on timing or technique for the swapped
  ingredients, e.g. "Add the chickpeas in the last 5 minutes". Do NOT rewrite the
  recipe's steps.
- total_minutes: your best estimate of the new total time, as a whole number."""


def build_adapted(
    recipe: Recipe,
    picks: dict[str, str],
    profile: UserProfile,
    kosher_style: KosherStyle | None = None,
) -> AdaptedRecipe:
    """One LLM call for the adjusted list, then a CODE re-check of the result.

    picks: original line -> chosen option's ingredient text (or LEAVE_OUT).
    """
    swaps = "\n".join(
        f"- '{orig}' -> {'remove it' if new == LEAVE_OUT else repr(new)}" for orig, new in picks.items()
    )
    prompt = _ADAPT_PROMPT.format(
        title=recipe.title,
        minutes=recipe.total_minutes or "unknown",
        all_lines="\n".join(f"- {i.raw}" for i in recipe.ingredients),
        swaps=swaps or "- none",
        needs=_describe_profile(profile, kosher_style),
    )
    reply = llm.chat_json([{"role": "user", "content": prompt}], _AdaptReply)
    ingredients = [line.strip() for line in reply.ingredients if line.strip()]

    # Re-check the INGREDIENTS only: the original title ("Bacon Pasta") still names
    # what was swapped out, and a title can't put anything on the plate.
    adapted = Recipe(
        url=recipe.url,
        title="",
        total_minutes=reply.total_minutes,
        ingredients=[Ingredient(raw=line) for line in ingredients],
    )
    remaining = _details(adapted, profile, kosher_style)
    notes = safety_notes(recipe, profile, kosher_style)
    leftover_dislikes = sorted({c.value for c in remaining if not c.hard})
    if leftover_dislikes:  # dislikes never block; just say so
        notes.append("Still contains something you dislike: " + ", ".join(leftover_dislikes) + ".")
    return AdaptedRecipe(
        title=f"{recipe.title} (adapted)",
        url=recipe.url,
        ingredients=ingredients,
        changes=reply.changes,
        cooking_notes=reply.cooking_notes[:4],
        total_minutes=reply.total_minutes,
        safety_notes=notes,
        still_conflicts=[c.message for c in remaining if c.hard],
    )


def safety_notes(recipe: Recipe, profile: UserProfile, kosher_style: KosherStyle | None) -> list[str]:
    """Warnings written by code, shown on every adapted card."""
    notes = ["AI-adapted: not tested by the recipe's author. Read the original steps "
             "and skip anything that uses a removed ingredient."]
    original = _details(recipe, profile, kosher_style)
    allergies = sorted({c.value for c in original if c.kind == "allergy"})
    if allergies:
        notes.append(
            "⚠️ The original recipe contains your allergen(s): " + ", ".join(allergies) + ". "
            "Check every label for 'may contain' warnings, use clean equipment, and watch for "
            "allergens mentioned only in the steps or garnish."
        )
    diets = {r.value.strip().lower() for r in profile.restrictions if r.type == "diet"}
    if "kosher" in diets:
        notes.append("Kosher: use kosher-certified meat and products"
                     + (f"; this is a {kosher_style} meal." if kosher_style else "."))
    if "halal" in diets:
        notes.append("Halal: use halal-certified meat and check labels for alcohol or gelatin.")
    return notes
