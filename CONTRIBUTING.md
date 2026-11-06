# Working together

Two people, one repo. The goal: rarely touch the same file at the same time.

## Setup (each person, once)
1. Clone the repo, create a virtual env, `pip install -r requirements.txt`.
2. `cp .env.example .env` and add **your own** Gemini and Tavily keys. Never commit `.env`.
3. `streamlit run app.py` and `pytest` should both work out of the box (sample data, no keys needed).

## Lanes
| | **Lane A: Agent core** | **Lane B: App & data** |
|---|---|---|
| Owns | `core/search.py`, `scrape.py`, `ingredients.py`, `filters.py`, `ranking.py`, `recommend.py`, `llm.py` | `app.py`, `pages/`, `core/db.py`, `core/shopping.py` |
| Builds | The pipeline that turns a request into 5 safe, ranked recipes | Profile, pantry, find-dinner, favorites, shopping list |
| Develops against | Real APIs + `scripts/try_search.py` | `USE_FAKE_RECOMMEND=1` sample data |

**Shared** (change only with the other person's OK, in its own small PR): `core/models.py`, `SPEC.md`, `requirements.txt`.

Phases and tasks are in `docs/TASKS.md`. They meet at **Phase 5**, when `USE_FAKE_RECOMMEND` is switched off.

## Git workflow
- `main` always works. Never commit directly to it.
- One task = one short-lived branch: `feature/ingredient-parsing`, `fix/pantry-crash`.
- Pull `main` before you start a branch and before you open a PR: `git pull origin main`.
- Open a pull request; your teammate skims and approves; then squash-merge.
  If your GitHub plan lets you, turn on branch protection ("require a pull request") for `main`.
- Keep PRs small (about a day of work). Big PRs don't get reviewed.
- CI runs `pytest` on every PR (`.github/workflows/tests.yml`).

## Merge conflicts
Pull `main` into your branch, resolve conflicts, run `pytest`, then push. If Claude Code helps
resolve one, **read the result**; a bad resolution can silently drop someone's work.

## Using Claude Code in this repo
- Each person runs their own sessions on their own branch. `CLAUDE.md` is loaded automatically.
- Tell it which task you're on and which lane you own.
- Commit after every working step so you can roll back.

## GitHub issues
`docs/issues.json` holds the task list. **One person, once**, after pushing the repo:
```
gh auth login                           # first time only
python scripts/create_issues.py --dry-run
python scripts/create_issues.py
```
No `gh` CLI? Create issues by hand from `docs/TASKS.md`.

## Secrets checklist
- `.env` is gitignored; double-check `git status` before every commit.
- If a key ever gets committed or pasted somewhere public, rotate it immediately.
