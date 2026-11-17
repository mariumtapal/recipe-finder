# 🧺 Nibble Nook

Your cozy little kitchen helper: tell it what you're craving and how much time you have, and it finds
real recipes on the internet that fit your allergies, diet, tastes and pantry. It remembers what you
loved, can adapt a recipe with AI swaps (e.g. make it kosher or vegetarian), and builds your shopping list.

(In the code and project docs the app is also called "Dinner Agent".)

## Run it on your own computer

You need about 10 minutes the first time. Steps are the same on Mac and Windows unless marked.

### 1. What you need first
- **Python 3.10 or newer.** Check with `python3 --version` (Mac) or `python --version` (Windows).
  If it's missing or older, install it from https://www.python.org/downloads/.
  > **Mac users:** many Macs come with Apple's Python **3.9**, which is too old (every page would
  > crash). After installing a newer Python, use its exact name in step 3, e.g. `python3.12 -m venv .venv`
  > instead of `python3 -m venv .venv`. Check with `python3.12 --version`.
- **Git**, to download the code: https://git-scm.com/downloads. (Or use GitHub's green
  **Code → Download ZIP** button and unzip it instead of step 2.)
- **Access to the repository** on GitHub. If it's private, ask the owner to add you as a collaborator.

### 2. Download the code
```bash
git clone https://github.com/mariumtapal/recipe-finder.git
cd recipe-finder
```
> The newest version of the app currently lives on the `explore/aviva` branch. Until it is merged into
> `main`, switch to it: `git switch explore/aviva`

### 3. Create a private Python environment and install the libraries
This keeps the app's libraries separate from anything else on your computer.

Mac:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Windows (Command Prompt or PowerShell):
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Your prompt should now start with `(.venv)`. **Every time** you open a new terminal to run the app,
go to the project folder and run the `activate` line again first.

### 4. Create your settings file
```bash
cp .env.example .env        # Windows: copy .env.example .env
```
Open `.env` in any text editor. As it comes, it uses built-in **sample recipes** and needs no keys,
so you can try the app right away. For real recipes from the web, get free keys and fill them in:

| Setting in `.env` | What it is | Where to get a free key |
| --- | --- | --- |
| `TAVILY_API_KEY` | Web search (needed for real recipes) | https://tavily.com |
| `LLM_API_KEY` | Main AI (Gemini): search ideas, the search agent, recipe swaps | https://aistudio.google.com |
| `FALLBACK_LLM_API_KEY` | Backup AI (Groq), used automatically when Gemini is busy | https://console.groq.com |

Then change `USE_FAKE_RECOMMEND=1` to `USE_FAKE_RECOMMEND=0`.

Paste each key right after the `=` with no spaces or quotes, and save the file. **Never share or
commit `.env`**: it holds your private keys (git already ignores it). Free-tier limits and model names
change; `.env.example` links to each provider's current model list.

### 5. Start the app
```bash
streamlit run app.py
```
Your browser opens the app at **http://localhost:8501** (if not, open that address yourself).
The first time, Streamlit may ask for an email in the terminal: just press Enter to skip.

To stop the app, click in the terminal and press **Ctrl+C**.

### Next time
```bash
cd recipe-finder
source .venv/bin/activate   # Windows: .venv\Scripts\activate
streamlit run app.py
```
If you pulled new code (`git pull`), run `pip install -r requirements.txt` again in case libraries changed.

### If something goes wrong
| What you see | What to do |
| --- | --- |
| `ModuleNotFoundError` or `command not found: streamlit` | The private environment isn't on: run the `activate` line from step 3 (prompt shows `(.venv)`) |
| "Nibble Nook needs Python 3.10 or newer" | Your environment was made with an old Python. Delete the `.venv` folder and redo step 3 with a newer Python (see step 1) |
| The app opens at `localhost:8502` | Another copy is already running on 8501. Stop the old one with Ctrl+C, or just use 8502 |
| It looks dark instead of pastel | In the app, click **⋮** (top right) → **Settings** and choose Light or the custom theme |
| "The AI couldn't …" or errors mentioning `503` | Gemini is busy. Add a Groq key as `FALLBACK_LLM_API_KEY` (step 4) and restart the app |
| Only sample recipes show up | Set `USE_FAKE_RECOMMEND=0` in `.env` and restart the app |
| Changed `.env` but nothing changed | Settings are read when the app starts: stop it (Ctrl+C) and run `streamlit run app.py` again |

## For developers

### Tests
```bash
pytest -q
```
No keys or internet needed; all AI and web calls are faked in the tests.

### Try search + scraping on its own
```bash
python scripts/try_search.py "30 minute salmon dinner"
```

### Project layout
```
app.py            the menu (st.navigation); run this file
home.py           the home page
ui.py             shared look: fonts, colors, cards, page banners
pages/            profile, pantry, find dinner, favorites, shopping list
core/             all logic (models, db, llm, search, scrape, filters, ranking, recommend, adapt, ...)
assets/           the logo and home-page picture
.streamlit/       the pastel color theme
tests/            pytest suite (no network or keys needed)
scripts/          command-line helpers
docs/TASKS.md     the task list, split into two lanes
SPEC.md           what we're building and why
CLAUDE.md         instructions for Claude Code
CONTRIBUTING.md   how we work together in git
```

## Disclaimer
Allergen and diet checks are a helper, not a guarantee or medical advice. Always read the actual ingredient list.
