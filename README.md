# 🍽️ Dinner Agent

An AI-assisted web app that finds dinner ideas on the internet that fit your dietary restrictions,
tastes, pantry and time limit. It remembers what you loved and builds your shopping list.

> Status: skeleton with working profile, pantry, favorites and shopping pages, a tested safety
> filter, and sample recipes. The real recommendation pipeline is still to be built. See `docs/TASKS.md`.

## Quick start
```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
streamlit run app.py
```
With the `.env` copied from `.env.example`, it runs with sample recipes (`USE_FAKE_RECOMMEND=1`). No keys needed.
Always turn on the virtual env (`source .venv/bin/activate`, prompt shows `(.venv)`) before running anything.

## Getting API keys (free tiers; limits change, check each site)
- **Gemini** (LLM): https://aistudio.google.com/ -> `LLM_API_KEY`
- **Tavily** (web search): https://tavily.com -> `TAVILY_API_KEY`
- **Groq** (optional fallback LLM): https://console.groq.com/ -> `FALLBACK_LLM_API_KEY`

Put them in `.env` (never commit it). Then try the search + scrape step on its own:
```bash
python scripts/try_search.py "30 minute salmon dinner"
```

## Tests
```bash
pytest -q
```

## Project layout
```
app.py            home page
pages/            Streamlit pages (profile, pantry, find dinner, favorites, shopping list)
core/             all logic (models, db, llm, search, scrape, filters, ranking, recommend, ...)
tests/            pytest suite (no network or keys needed)
scripts/          command-line helpers
docs/TASKS.md     the task list, split into two lanes
SPEC.md           what we're building and why
CLAUDE.md         instructions for Claude Code
CONTRIBUTING.md   how we work together in git
```

## Disclaimer
Allergen and diet checks are a helper, not a guarantee or medical advice. Always read the actual ingredient list.
