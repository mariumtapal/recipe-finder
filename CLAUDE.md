# CLAUDE.md

Guidance for Claude Code working in this repo. Read `SPEC.md` first, and `docs/TASKS.md` for what's planned.

## What this is
"Dinner Agent": a Streamlit web app (Python) that finds 5 recipe ideas from the internet
based on the user's restrictions, pantry, ratings and time limit, and builds shopping lists.
Student project built by two teammates in parallel lanes.

## Commands
- Setup: `python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`
- Run app: `streamlit run app.py`
- Tests: `pytest -q` (must pass before every commit; none need API keys or network)
- Try search+scrape: `python scripts/try_search.py "salmon dinner"` (needs TAVILY_API_KEY)

## Architecture rules
- UI lives in `app.py` and `pages/`. Logic lives in `core/`. **`core/` must never import Streamlit.**
- `core/models.py` is the shared contract between teammates. Don't change it (or the signatures
  of functions other lane's code calls) without saying so in your summary.
- **All LLM calls go through `core/llm.py`** (`chat`, `chat_json`). Don't import `openai` elsewhere.
- Use Pydantic models for any structured data from an LLM; validate it.
- Batch LLM calls (one call per recipe/batch, never per ingredient line). Free-tier quotas are small.
- Database access only through `core/db.py` functions.

## Safety rules (important)
- Allergy / diet / dislike / time checks are **pure code in `core/filters.py`**. Never replace them
  with an LLM judgment. When unsure, block the recipe.
- Any new allergen term or diet needs a test in `tests/test_filters.py`.
- Never store or display recipe instruction text; store title, time, ingredients, and link to the source.

## Secrets
- Keys live in `.env` (gitignored). Never print, log, or commit them. Use `.env.example` for names only.
- Do NOT set or use `ANTHROPIC_API_KEY` in this project.

## Streamlit gotchas
- The script reruns top-to-bottom on every interaction. Persist across reruns with `st.session_state`.
- Widgets inside `st.form` only apply on submit.
- Call `db.init_db()` near the top of each page.
- Slow calls (search, scraping, LLM) need `st.spinner` and error handling that shows a friendly message.

## Libraries to double-check (APIs change; don't guess)
- `recipe-scrapers` v15: use `scrape_html(html=..., org_url=..., supported_only=False)`.
- Free-tier model names and limits change. Read `.env.example`, and verify in the provider's docs.
- Run code after writing it; don't assume it works.

## Style
- Python 3.10+, type hints, small functions, docstrings that say *why*.
- Tests with pytest in `tests/`; temp DB fixture is in `tests/conftest.py`.

## Workflow
- Work on a feature branch (`feature/<short-name>`), never directly on `main`.
- One task per session. Run `pytest -q` and fix failures before committing.
- Small commits with clear messages. Summarize what changed and how to test it.
- Lane A (agent core) owns: `core/{search,scrape,ingredients,filters,ranking,recommend,llm}.py`.
- Lane B (app & data) owns: `app.py`, `pages/`, `core/{db,shopping}.py`.
- Shared (change only with the teammate's OK): `core/models.py`, `SPEC.md`, `requirements.txt`.
- Stay in the lane of the person you're working for unless asked.
