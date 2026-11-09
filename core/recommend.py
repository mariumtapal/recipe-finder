"""The recommendation pipeline: turn "fish, 30 min" into five recipes.

FIRST VERSION (no LLM yet). What runs today:

 1. Load context:    db.get_profile(), db.list_pantry(), db.list_favorites()
 2. Queries:         build_queries() - plain "<request> recipe" for now, plus one
                     backup query only if the first doesn't yield enough. (TODO: LLM
                     writes 2-3 specific queries using favorites.)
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

from . import db, filters, ranking, scrape, search
from .models import PantryItem, RatedRecipe, Recipe, UserProfile
from .sample_data import fake_recipes
from .sites import normalize_url

MAX_SEARCHES = 2  # Tavily credits per request, at most (free tier is small)
RESULTS_PER_SEARCH = 12
SCRAPE_WORKERS = 6


class RecommendResult(BaseModel):
    recipes: list[Recipe] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)  # friendly messages for the UI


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
    return run_pipeline(
        request,
        max_minutes,
        n,
        profile=db.get_profile(),
        pantry=db.list_pantry(),
        favorites=db.list_favorites(),
    )


def build_queries(request: str) -> list[str]:
    """Search queries to try, in order. Later ones run only if needed."""
    request = request.strip()
    return [f"{request} recipe", f"easy {request} dinner recipe"][:MAX_SEARCHES]


def run_pipeline(
    request: str,
    max_minutes: int,
    n: int,
    profile: UserProfile,
    pantry: list[PantryItem],
    favorites: list[RatedRecipe],
    search_fn: Callable[[str], list[search.SearchHit]] | None = None,
    scrape_fn: Callable[[str], Recipe | None] | None = None,
) -> RecommendResult:
    """Steps 2-9. Takes everything it needs as arguments so tests can pass fakes
    instead of hitting the network or the database."""
    search_fn = search_fn or (lambda q: search.web_search(q, max_results=RESULTS_PER_SEARCH))
    scrape_fn = scrape_fn or scrape.scrape_recipe

    notes = [
        f"Can't check the diet '{r.value}' yet, so these results may not fit it."
        for r in filters.unsupported_restrictions(profile)
    ]
    tally = _Tally()
    passing: list[Recipe] = []
    seen: set[str] = set()

    for query in build_queries(request):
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
            elif filters.find_conflicts(recipe, profile):
                tally.conflicts += 1
            else:
                passing.append(recipe)
        if len(passing) >= n:
            break  # enough: don't spend another search credit

    ranked = sorted(passing, key=lambda r: ranking.score_recipe(r, pantry, favorites), reverse=True)
    top = ranked[:n]
    if len(top) < n:
        notes.append(_shortfall_message(len(top), n, max_minutes, tally))
    return RecommendResult(recipes=top, notes=notes)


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
