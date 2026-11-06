# Dinner Agent: Project Spec

## Problem
We cook dinner many nights a week and love trying new things, but searching for
recipes that use ingredients we have, fit our food preferences and dietary
restrictions, and don't take too long is tedious.

## Goal
An AI-assisted web app that:
1. **Remembers** dietary restrictions, likes/dislikes, and foods on hand.
2. Takes a basic request ("fish", "pasta", "something with chicken") and a
   **maximum cooking time**.
3. **Searches the internet** and returns **five recipe options**, favoring recipes
   similar to ones we've liked and rated.
4. **Saves recipes we rate highly** (4-5 stars) as favorites for future use.
5. **Generates a shopping list** from chosen recipes (minus what's in the pantry).

## MVP scope
- Single user, runs locally. No accounts.
- Streamlit UI, SQLite storage, Python only.
- Free-tier LLM (Gemini; Groq as fallback) and free-tier web search (Tavily).

## Non-goals (for now)
- Multi-user accounts, mobile app, meal calendars, nutrition tracking, storing or
  republishing recipe instructions (we link to the source instead).

## User flow
1. Profile: add allergies / diets / avoid items / likes / dislikes.
2. Pantry: add ingredients on hand.
3. Find Dinner: type a request, pick max minutes, get five cards.
4. After cooking: rate a recipe 1-5 stars. 4+ goes to Favorites and shapes future results.
5. Shopping List: add missing ingredients from any recipe; check items off.

## Architecture
```
Streamlit pages (app.py, pages/)      <- UI only
        |
        v
core/                                 <- all logic, no Streamlit imports
  models.py       shared Pydantic models (THE CONTRACT)
  db.py           SQLite via SQLModel
  llm.py          the only place that calls an LLM (OpenAI-compatible API)
  search.py       Tavily web search
  scrape.py       URL -> structured Recipe (recipe-scrapers)
  ingredients.py  "2 cloves garlic" -> {name, qty, unit}   (LLM, cached)
  filters.py      HARD constraints: time, allergies, diets, dislikes (pure code)
  ranking.py      pantry overlap + taste similarity
  recommend.py    the pipeline
  shopping.py     merge lists, subtract pantry
```

## Recommendation pipeline
1. Load profile, pantry, rated recipes.
2. LLM proposes 2-3 search queries.
3. Search; collect candidate URLs.
4. Scrape each into a `Recipe` (skip failures; fetch extras).
5. Parse ingredient lines into structured form.
6. **Hard filters in code** (time, allergens, diets, dislikes).
7. Rank by pantry overlap + similarity to favorites.
8. LLM writes a one-line "why this fits" for the top five.
9. Return five recipes (or fewer, with an explanation).

The LLM handles fuzzy work (queries, parsing, explanations). Safety-critical
decisions are made by plain code.

## Data model (SQLite)
`restrictions(type, value)`, `preferences(kind, item)`, `pantry_items(name, quantity, unit, expires_on)`,
`recipes(url unique, title, image_url, total_minutes, source_site, ingredients_json)`,
`ratings(recipe_id, rating 1-5, notes, rated_at)`, `shopping_items(name, quantity, unit, recipe_url, checked)`.
Rating >= 4 (`FAVORITE_THRESHOLD`) = favorite.

## Safety requirements
- Allergen/diet/dislike checks are **code, not prompts**, run on every recipe, every time.
- When unsure, block (e.g. missing ingredient list + any restriction = rejected).
- Diets we can't enforce are shown to the user as a warning, never silently ignored.
- The app is a helper, not medical advice. Say so in the UI.

## Constraints
- Free-tier rate limits: batch LLM calls, cache searches and scraped recipes, limit searches per request.
- Copyright: store facts (title, time, ingredients) and link to the source; don't republish instructions text.

## Acceptance criteria
- A nut allergy never yields a recipe containing nuts (including hidden sources like pesto).
- Nothing over the requested time limit is shown.
- Rating a recipe 4+ makes it appear in Favorites and influences later results.
- Shopping list merges duplicate ingredients and omits pantry items.
- The app still works (with clear messages) when the LLM or search API fails.
