# Task list

Source of truth is `issues.json`; create GitHub issues from it with
`python scripts/create_issues.py` (see CONTRIBUTING.md). Phases are roughly in order;
Lane A and Lane B work in parallel within a phase.

## Phase 0

### [P0] Both teammates get the app running locally  
*Both*

**Goal**
Everyone can run the app and tests on their own machine with their own API keys.

**Files**
`README.md`, `.env.example`

**Done when**
- [ ] Repo cloned, virtual env created, `pip install -r requirements.txt` works
- [ ] `.env` created from `.env.example` with YOUR OWN Gemini and Tavily keys (not committed!)
- [ ] `streamlit run app.py` opens the app and every page loads (sample recipes show on Find Dinner)
- [ ] `pytest` passes

### [P0] Review and agree on the shared contract  
*Both*

**Goal**
Read `core/models.py` and `core/db.py` together and agree they're right BEFORE splitting up. These are the interfaces between your two lanes; changing them later costs both of you.

**Files**
`core/models.py`, `core/db.py`, `SPEC.md`

**Done when**
- [ ] Both teammates have read SPEC.md and the models
- [ ] Any changes agreed and merged in one PR
- [ ] Function signatures for `recommend()`, `parse_ingredients()`, `build_shopping_list()` agreed

## Phase 1

### [P1] Real search + scrape returns 5 parsed recipes  
*Lane A (agent core)*

**Goal**
Prove the internet part works: query in, real structured recipes out. Use `scripts/try_search.py` (already written) and improve it.

**Files**
`core/search.py`, `core/scrape.py`, `scripts/try_search.py`

**Done when**
- [ ] Running the script with 5 different queries gives 5 recipes each most of the time
- [ ] Sites that fail or block us are skipped quietly; extra candidates are fetched to compensate
- [ ] Note which sites scrape well vs. badly in a short comment or doc
- [ ] Search usage stays small (Tavily free credits are limited)

### [P1] Polish the Profile and Pantry pages  
*Lane B (app & data)*

**Goal**
Basic versions exist. Make them pleasant and robust.

**Files**
`pages/1_Profile.py`, `pages/2_Pantry.py`

**Done when**
- [ ] Pantry items can be edited (quantity/unit), not just added and removed
- [ ] Optional expiry date on pantry items, with a visible 'expiring soon' hint
- [ ] Helpful empty states and input validation
- [ ] Smoke tests in `tests/test_pages.py` still pass

## Phase 2

### [P2] Parse ingredient lines with the LLM  
*Lane A (agent core)*

**Goal**
Turn '2 cloves garlic, minced' into {name: garlic, quantity: 2, unit: clove}. One batched LLM call per recipe, validated with Pydantic, cached in the DB.

**Files**
`core/ingredients.py`, `core/llm.py`, `tests/`

**Done when**
- [ ] `parse_ingredients(list[str]) -> list[Ingredient]` implemented
- [ ] One LLM call per recipe (not per line)
- [ ] Parsed results are saved so a recipe is never parsed twice
- [ ] Tests with a mocked LLM cover normal and malformed replies

### [P2] Extend the allergen and diet filters (and test every term)  
*Lane A (agent core)*

**Goal**
The starter list in `core/filters.py` is conservative but small. Grow it. This is the safety-critical piece of the app.

**Files**
`core/filters.py`, `tests/test_filters.py`

**Done when**
- [ ] More allergen families/hidden sources and more diets (e.g. pescatarian edge cases, gluten-free)
- [ ] Every added term has a test
- [ ] Unsupported diets are still surfaced to the user (never silently ignored)
- [ ] Teammate B has reviewed the PR and tried to break it

### [P2] Polish the Find Dinner page  
*Lane B (app & data)*

**Goal**
Make searching feel good, using the sample data until the real pipeline lands.

**Files**
`pages/3_Find_Dinner.py`

**Done when**
- [ ] Clear loading state and friendly error messages (no stack traces)
- [ ] Sensible empty state when fewer than 5 recipes are found, with a message explaining why
- [ ] Results survive Streamlit reruns (session_state)
- [ ] Layout works on a phone-width window

## Phase 3

### [P3] Build the real recommend() pipeline  
*Lane A (agent core)*

**Goal**
Implement the 9 steps documented at the top of `core/recommend.py`, each as a small testable function.

**Files**
`core/recommend.py`, `tests/`

**Done when**
- [ ] Request + time limit in, up to 5 filtered, ranked recipes out
- [ ] Hard filters run in code on every candidate, always
- [ ] LLM calls: query generation (<=3 queries) and one batch of 'why it fits' blurbs
- [ ] Fails gracefully (returns what it has + a message) on API errors
- [ ] Works with `USE_FAKE_RECOMMEND=0` in the real app

### [P3] Learn tastes from ratings  
*Lane A (agent core)*

**Goal**
Use `db.list_rated_recipes()` so highly rated recipes pull future suggestions toward similar food and low ratings push away.

**Files**
`core/ranking.py`, `core/recommend.py`

**Done when**
- [ ] High-rated recipes influence both the search queries and the ranking
- [ ] Low-rated recipes reduce similar results
- [ ] Tests demonstrate the effect on ranking order

### [P3] Favorites page features  
*Lane B (app & data)*

**Goal**
Make Favorites genuinely useful.

**Files**
`pages/4_Favorites.py`, `core/db.py`

**Done when**
- [ ] Search/filter favorites by title or ingredient
- [ ] Re-rate or remove a favorite
- [ ] 'Cook this again' adds its missing ingredients to the shopping list

## Phase 4

### [P4] Shopping list: merge, convert, subtract pantry, group  
*Lane B (app & data)*

**Goal**
Implement `core/shopping.py` and upgrade the shopping page.

**Files**
`core/shopping.py`, `pages/5_Shopping_List.py`, `tests/`

**Done when**
- [ ] Duplicate ingredients across recipes merge into one line with summed quantity
- [ ] Compatible units convert (tsp/tbsp/cup, g/kg/oz/lb)
- [ ] Pantry quantities are subtracted; fully covered items are omitted
- [ ] Items grouped by category
- [ ] Tests cover merging, conversion, and pantry subtraction

### [P4] Hardening: caching, fallback provider, rate limits  
*Lane A (agent core)*

**Goal**
Free tiers have limits; the app must degrade gracefully.

**Files**
`core/llm.py`, `core/search.py`, `core/scrape.py`

**Done when**
- [ ] Search results and scraped recipes are cached (e.g. in the DB or `.cache/`)
- [ ] Fallback LLM provider is tested by simulating a primary failure
- [ ] Timeouts everywhere; rate-limit errors show a friendly message

## Phase 5

### [P5] Integration: switch to the real pipeline and test end to end  
*Both*

**Goal**
Set `USE_FAKE_RECOMMEND=0` and run the whole flow on both machines.

**Files**
everything

**Done when**
- [ ] Profile -> Pantry -> Find Dinner -> rate -> Favorites -> Shopping List works with real data
- [ ] Bugs found are filed as issues

### [P5] Safety review: try to break each other's allergen handling  
*Both*

**Goal**
Each person tests the other's work with nasty ingredient lines (hidden nuts, 'may contain', foreign names, plurals, typos).

**Files**
`core/filters.py`, `tests/test_filters.py`

**Done when**
- [ ] At least 15 adversarial ingredient lines tried
- [ ] Misses become new tests and fixes
- [ ] The UI clearly says it's a helper, not a guarantee

### [P5] Write and run the end-to-end evaluation set  
*Lane A (agent core)*

**Goal**
A fixed list of 10-15 realistic requests with expected properties, run before every demo.

**Files**
`tests/` or `docs/eval.md`

**Done when**
- [ ] Includes cases like 'nut allergy + 20 minutes', 'vegetarian pasta', 'nothing in pantry'
- [ ] Checks: restrictions never violated, time limit respected, 5 results (or a clear message)
- [ ] Results recorded so you can show improvement

## Phase 6

### [P6] README polish, demo script, and deployment plan  
*Lane B (app & data)*

**Goal**
Make the project easy for a grader to run and see.

**Files**
`README.md`, `docs/`

**Done when**
- [ ] README has setup + a 2-minute demo walkthrough
- [ ] Decided: run locally for the demo, or deploy (note that free hosts may reset local SQLite files)
- [ ] Screenshots added to README

### [P6] Final presentation / report  
*Both*

**Goal**
Explain the problem, architecture, what you learned about agents, free-tier constraints, and safety decisions.

**Files**
`docs/`

**Done when**
- [ ] Architecture diagram
- [ ] Demo rehearsed
- [ ] Limitations and future work listed
