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
- **The code**, either as a **ZIP file** (no Git needed) or with **Git** (https://git-scm.com/downloads).
  See step 2. If you use Git and the repository is private, ask the owner to add you as a collaborator.

### 2. Get the code

**Option A: from a ZIP file (no Git needed)**
1. Unzip it (Mac: double-click it. Windows: right-click → **Extract All**). You can also get the ZIP from
   GitHub's green **Code → Download ZIP** button.
2. You'll get a folder, maybe called `recipe-finder-main`. Put it somewhere easy, like your Documents folder.
   Make sure `app.py` is directly inside it (not inside a second folder).
3. Open a terminal **in that folder**:
   - **Mac:** open the Terminal app, type `cd ` (with a space), drag the folder onto the window, press Enter.
   - **Windows:** open the folder in File Explorer, click the address bar, type `cmd`, press Enter.

**Option B: with Git**
```bash
git clone https://github.com/mariumtapal/recipe-finder.git
cd recipe-finder
```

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

### 4. Create your settings file (`.env`)
```bash
cp .env.example .env        # Windows: copy .env.example .env
```
> Files starting with a dot are hidden. On a Mac press **Cmd+Shift+.** in Finder to show them; on Windows,
> use the command above (or View → Show → Hidden items). Open `.env` in any plain text editor
> (TextEdit in plain-text mode, Notepad, VS Code). Don't use Word.

As it comes, the app uses built-in **sample recipes** and needs no keys, so you can try it right away.
For real recipes from the web, fill in the settings below, then change `USE_FAKE_RECOMMEND=1` to
`USE_FAKE_RECOMMEND=0`.

**Web search (needed for real recipes)**
```
TAVILY_API_KEY=your-key-here
```
Free key at https://tavily.com.

**Your AI (the "main" LLM)**: it writes search ideas, runs the search agent and suggests recipe swaps.
Any provider with an OpenAI-compatible API works. Each AI needs three lines:
```
LLM_API_KEY=your-key-here
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
LLM_MODEL=gemini-3-flash-preview
```

**A backup AI (fallback, optional but recommended)**: if the main AI errors or is busy (free tiers often
return `503` or rate-limit errors), the app tries this one automatically. It uses the **same three
settings with a `FALLBACK_` prefix**, and you can use a different provider:
```
FALLBACK_LLM_API_KEY=your-key-here
FALLBACK_LLM_BASE_URL=https://api.groq.com/openai/v1
FALLBACK_LLM_MODEL=openai/gpt-oss-120b
```
The names must match exactly. A key saved under another name (say `NVIDIA_API_KEY`) is ignored, and
the fallback then silently never runs.

**Using a different AI:** replace the key, base URL and model on the matching lines. Common choices:

| Provider | `..._BASE_URL` | Get a key / find model names |
| --- | --- | --- |
| Google Gemini | `https://generativelanguage.googleapis.com/v1beta/openai/` | https://aistudio.google.com |
| Groq | `https://api.groq.com/openai/v1` | https://console.groq.com |
| OpenRouter | `https://openrouter.ai/api/v1` | https://openrouter.ai |
| OpenAI | `https://api.openai.com/v1` | https://platform.openai.com |
| NVIDIA | `https://integrate.api.nvidia.com/v1` | https://build.nvidia.com |

Model names and free-tier limits change often, so copy the current name from the provider's model list
rather than from here. A wrong model name makes every AI call fail.

Rules for the file: no spaces around `=`, no quotes, one setting per line. Leave the fallback lines empty
(or delete them) if you only have one AI. Save the file. **Never share or commit `.env`**: it holds your
private keys (git already ignores it).

### 5. Start the app
```bash
streamlit run app.py
```
Your browser opens the app at **http://localhost:8501** (if not, open that address yourself).
The first time, Streamlit may ask for an email in the terminal: just press Enter to skip.

To stop the app, click in the terminal and press **Ctrl+C**.

### Next time
```bash
cd recipe-finder            # or wherever you unzipped it
source .venv/bin/activate   # Windows: .venv\Scripts\activate
streamlit run app.py
```
If you got new code (`git pull`, or a new ZIP), run `pip install -r requirements.txt` again in case libraries changed.
With a new ZIP, copy your old `.env` (and `recipe_agent.db`, which holds your profile, favorites and
shopping list) into the new folder.

### If something goes wrong
| What you see | What to do |
| --- | --- |
| `ModuleNotFoundError` or `command not found: streamlit` | The private environment isn't on: run the `activate` line from step 3 (prompt shows `(.venv)`) |
| "Nibble Nook needs Python 3.10 or newer" | Your environment was made with an old Python. Delete the `.venv` folder and redo step 3 with a newer Python (see step 1) |
| The app opens at `localhost:8502` | Another copy is already running on 8501. Stop the old one with Ctrl+C, or just use 8502 |
| It looks dark instead of pastel | In the app, click **⋮** (top right) → **Settings** and choose Light or the custom theme |
| "The AI couldn't …" or errors mentioning `503` | Gemini is busy. Add a backup AI with the `FALLBACK_LLM_...` settings (step 4) and restart the app |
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
