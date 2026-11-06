"""The recommendation pipeline: turn "fish, 30 min" into five recipes.

>>> LANE A: the real pipeline is NOT IMPLEMENTED YET <<<
Until it is, set USE_FAKE_RECOMMEND=1 in .env and the UI uses sample recipes.

Pipeline to build (keep each step a small, separately testable function):

 1. Load context:    db.get_profile(), db.list_pantry(), db.list_rated_recipes()
 2. Queries:         ask the LLM (llm.chat_json) for 2-3 search queries that fit the
                     request + the user's favorites. Keep it to 3 max (search quota!).
 3. Search:          search.web_search(query) for each query; dedupe URLs.
 4. Scrape:          scrape.scrape_recipe(url) for candidates. Many will fail, so
                     fetch ~12-15 candidates to end up with enough.
 5. Parse:           ingredients.parse_ingredients(...) for each surviving recipe.
 6. HARD FILTERS:    filters.passes_filters(...)  (time, allergies, diets, dislikes).
                     Pure code. Never skip, never delegate to the LLM.
 7. Rank:            ranking.score_recipe(...); keep the top n.
 8. Explain:         one LLM call writing a one-line `why_it_fits` for each of the n.
 9. Return list[Recipe].

Handle failures gracefully: if fewer than n recipes survive, return what you have
(plus a message the UI can show), don't crash.
"""
import os

from .models import Recipe
from .sample_data import fake_recipes


def recommend(request: str, max_minutes: int, n: int = 5) -> list[Recipe]:
    if os.getenv("USE_FAKE_RECOMMEND", "0") == "1":
        return fake_recipes(request, max_minutes, n)
    raise NotImplementedError(
        "The real recommendation pipeline isn't built yet. "
        "Set USE_FAKE_RECOMMEND=1 in .env to use sample recipes."
    )
