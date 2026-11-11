"""The recommendation pipeline: turn "fish, 30 min" into five recipes.

What runs today:

 1. Load context:    db.get_profile(), db.list_pantry(), db.list_favorites()
 2. Queries:         suggest_queries() - ONE Gemini call (llm.chat_json) writes up to 3
                     specific single-dish queries using the request, profile and
                     favorites. Falls back to build_queries() (plain "<request> recipe")
                     if the LLM isn't configured or fails. Queries run one at a time and
                     stop as soon as there are enough recipes, to save search credits.
 3. Search:          search.web_search() - blocked sites and duplicate pages removed.
 4. Scrape:          scrape.scrape_recipe() on all candidates, in parallel.
 5. Parse:           TODO - ingredients.parse_ingredients(). Filters work on the raw
                     ingredient lines meanwhile.
 6. HARD FILTERS:    filters.within_time() + filters.find_conflicts() on EVERY recipe.
                     Pure code. Never skip, never delegate to the LLM. Unknown cooking
                     time is blocked (we can't promise it fits).
 7. Rank:            ranking.score_recipe() (pantry overlap + similarity to favorites).
 8. Explain:         TODO - one LLM call writing `why_it_fits` for the top n.
 9. Return:          RecommendResult(recipes, notes). Fewer than n comes with notes
                     explaining why, never a crash.

Set USE_FAKE_RECOMMEND=1 in .env to use the sample recipes instead (no API calls).
"""
import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from pydantic import BaseModel, Field

from . import db, filters, llm, ranking, scrape, search
from .models import PantryItem, RatedRecipe, Recipe, UserProfile
from .sample_data import fake_recipes
from .sites import normalize_url

MAX_SEARCHES = 3  # Tavily credits per request, at most (free tier is small)
RESULTS_PER_SEARCH = 12
SCRAPE_WORKERS = 6


MAX_ADAPTABLE = 3  # "could work with changes" suggestions to keep


class AdaptableRecipe(BaseModel):
    """A recipe that fails only on things an ingredient swap could fix."""
    recipe: Recipe
    conflicts: list[filters.Conflict]


class RecommendResult(BaseModel):
    recipes: list[Recipe] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)  # friendly messages for the UI
    adaptable: list[AdaptableRecipe] = Field(default_factory=list)  # shown only if the user opts in
    # recipe url -> what in it the user dislikes. Soft: the recipe is still shown.
    dislikes: dict[str, list[str]] = Field(default_factory=dict)
    # recipe url -> reminders like "use the gluten-free option in '...'". Soft too.
    reminders: dict[str, list[str]] = Field(default_factory=dict)


class _Tally(BaseModel):
    """Why candidates were dropped, so we can explain a short list."""
    unreadable: int = 0
    too_slow: int = 0
    no_time: int = 0
    conflicts: int = 0


def recommend(request: str, max_minutes: int, n: int = 5) -> list[Recipe]:
    """Just the recipes (kept for callers that don't show notes)."""
    return recommend_with_notes(request, max_minutes, n).recipes


def recommend_with_notes(request: str, max_minutes: int, n: int = 5) -> RecommendResult:
    """Entry point for the UI: recipes plus messages explaining any shortfall."""
    if os.getenv("USE_FAKE_RECOMMEND", "0") == "1":
        return RecommendResult(recipes=fake_recipes(request, max_minutes, n))
    profile, favorites = db.get_profile(), db.list_favorites()
    queries, note = suggest_queries(request, max_minutes, profile, favorites)
    result = run_pipeline(
        request,
        max_minutes,
        n,
        profile=profile,
        pantry=db.list_pantry(),
        favorites=favorites,
        queries=queries,
    )
    if note:
        result.notes.insert(0, note)
    return result


def build_queries(request: str) -> list[str]:
    """Plain fallback queries (no LLM), in order. Later ones run only if needed."""
    request = request.strip()
    return [f"{request} recipe", f"easy {request} dinner recipe"][:MAX_SEARCHES]


# ------------------------------------------------------------ LLM queries
class QueryPlan(BaseModel):
    """What we ask Gemini to return; validated by Pydantic."""
    queries: list[str] = Field(min_length=1)  # extras are cut in _clean_queries, not rejected


_QUERY_PROMPT = """You write web search queries that find SINGLE recipe pages (one dish per page).

Request: {request}
Maximum total cooking time: {max_minutes} minutes
Allergies / diets / avoid: {restrictions}
Likes: {likes}
Dislikes: {dislikes}
Recipes they rated highly: {favorites}

Write {k} different search queries, best first. Rules:
- Each names ONE specific dish that fits the request, e.g. "honey garlic chicken thighs recipe".
- Each ends with the word "recipe".
- Lean toward dishes doable in the time limit and similar to their likes and favorites.
- Respect allergies, diets and dislikes (e.g. add "vegetarian" or "nut-free" when relevant).
- Never write list-style queries ("best", "ideas", "roundup", "easy recipes for").
- Keep each under 10 words."""


def suggest_queries(
    request: str, max_minutes: int, profile: UserProfile, favorites: list[RatedRecipe]
) -> tuple[list[str], str | None]:
    """Ask Gemini for specific search queries (one LLM call).

    Specific dish names find single recipe pages instead of "best of" list pages,
    which can't be scraped. This only steers the SEARCH: every recipe found still
    goes through the code filters, so a bad query can never let an allergen through.
    Returns (queries, note); the note is set when we had to fall back.
    """
    prompt = _QUERY_PROMPT.format(
        request=request.strip(),
        max_minutes=max_minutes,
        restrictions=", ".join(f"{r.type}: {r.value}" for r in profile.restrictions) or "none",
        likes=", ".join(profile.likes) or "none",
        dislikes=", ".join(profile.dislikes) or "none",
        favorites=", ".join(f.title for f in favorites[:5]) or "none",
        k=MAX_SEARCHES,
    )
    try:
        plan = llm.chat_json([{"role": "user", "content": prompt}], QueryPlan)
    except Exception:  # not configured, rate limited, bad JSON twice...
        return build_queries(request), "Couldn't reach the AI for search ideas, so used a basic search."
    queries = _clean_queries(plan.queries)
    if not queries:
        return build_queries(request), None
    return queries, None


def _clean_queries(raw: list[str]) -> list[str]:
    """Trim, cap length, make sure each asks for a recipe, drop duplicates."""
    out: list[str] = []
    for q in raw:
        q = " ".join(q.split())[:100].strip(" \"'")
        if not q:
            continue
        if "recipe" not in q.lower():
            q += " recipe"
        if q.lower() not in (o.lower() for o in out):
            out.append(q)
    return out[:MAX_SEARCHES]


def run_pipeline(
    request: str,
    max_minutes: int,
    n: int,
    profile: UserProfile,
    pantry: list[PantryItem],
    favorites: list[RatedRecipe],
    search_fn: Callable[[str], list[search.SearchHit]] | None = None,
    scrape_fn: Callable[[str], Recipe | None] | None = None,
    queries: list[str] | None = None,
) -> RecommendResult:
    """Steps 3-9. Takes everything it needs as arguments so tests can pass fakes
    instead of hitting the network, the database or the LLM."""
    search_fn = search_fn or (lambda q: search.web_search(q, max_results=RESULTS_PER_SEARCH))
    scrape_fn = scrape_fn or scrape.scrape_recipe

    notes = [
        f"Can't check the diet '{r.value}' yet, so these results may not fit it."
        for r in filters.unsupported_restrictions(profile)
    ]
    tally = _Tally()
    passing: list[Recipe] = []
    adaptable: list[AdaptableRecipe] = []
    disliked: dict[str, list[str]] = {}
    reminders: dict[str, list[str]] = {}
    seen: set[str] = set()

    for query in (queries or build_queries(request))[:MAX_SEARCHES]:
        try:
            hits = search_fn(query)
        except search.SearchError as e:
            notes.append(f"Web search failed: {e}")
            break
        urls = [h.url for h in hits if normalize_url(h.url) not in seen]
        seen.update(normalize_url(u) for u in urls)
        for recipe in _scrape_all(urls, scrape_fn):
            if recipe is None:
                tally.unreadable += 1
            elif recipe.total_minutes is None:
                tally.no_time += 1
            elif not filters.within_time(recipe, max_minutes):
                tally.too_slow += 1
            else:
                conflicts = filters.find_conflict_details(recipe, profile)
                if any(c.hard for c in conflicts):
                    tally.conflicts += 1
                    if all(c.adaptable for c in conflicts):
                        adaptable.append(AdaptableRecipe(recipe=recipe, conflicts=conflicts))
                else:
                    passing.append(recipe)
                    # only soft conflicts: keep it, but label it
                    if dl := sorted({c.value for c in conflicts if c.kind == "dislike"}):
                        disliked[recipe.url] = dl
                    if rm := list(dict.fromkeys(c.message for c in conflicts if c.kind == "choose-option")):
                        reminders[recipe.url] = rm
        if len(passing) >= n:
            break  # enough: don't spend another search credit

    def score(r: Recipe) -> float:
        return ranking.score_recipe(r, pantry, favorites)

    # Recipes without dislikes first, then by score.
    top = sorted(passing, key=lambda r: (r.url in disliked, -score(r)))[:n]
    if len(top) < n:
        notes.append(_shortfall_message(len(top), n, max_minutes, tally))
    # Fewest swaps first (less to change = more likely to work), then best score.
    adaptable.sort(key=lambda a: (len(a.conflicts), -score(a.recipe)))
    return RecommendResult(
        recipes=top,
        notes=notes,
        adaptable=adaptable[:MAX_ADAPTABLE],
        dislikes={r.url: disliked[r.url] for r in top if r.url in disliked},
        reminders={r.url: reminders[r.url] for r in top if r.url in reminders},
    )


def _scrape_all(urls: list[str], scrape_fn: Callable[[str], Recipe | None]) -> list[Recipe | None]:
    """Scrape pages in parallel: each page takes a second or more, so doing
    them one by one would make the user wait far too long."""
    if not urls:
        return []
    with ThreadPoolExecutor(max_workers=SCRAPE_WORKERS) as pool:
        return list(pool.map(_safe(scrape_fn), urls))


def _safe(scrape_fn: Callable[[str], Recipe | None]) -> Callable[[str], Recipe | None]:
    """One broken page must never break the whole search."""
    def run(url: str) -> Recipe | None:
        try:
            return scrape_fn(url)
        except Exception:
            return None
    return run


def _shortfall_message(found: int, n: int, max_minutes: int, t: _Tally) -> str:
    reasons = []
    if t.too_slow:
        reasons.append(f"{t.too_slow} took longer than {max_minutes} minutes")
    if t.no_time:
        reasons.append(f"{t.no_time} didn't list a cooking time")
    if t.conflicts:
        reasons.append(f"{t.conflicts} conflicted with your allergies, diet or dislikes")
    if t.unreadable:
        reasons.append(f"{t.unreadable} pages weren't readable recipes")
    why = (" Skipped: " + "; ".join(reasons) + ".") if reasons else ""
    tip = " Try a longer time limit or a broader request." if t.too_slow or t.no_time else ""
    return f"Found {found} of {n} recipes.{why}{tip}"
