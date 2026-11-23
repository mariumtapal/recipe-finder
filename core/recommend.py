"""The recommendation pipeline: turn "fish, 30 min" into five recipes.

What runs today:

 1. Load context:    db.get_profile(), db.list_pantry(), db.list_favorites()
 2. Plan:            suggest_queries() - ONE Gemini call (llm.chat_json) writes up to 3
                     specific single-dish queries using the request, profile and
                     favorites. Falls back to build_queries() (plain "<request> recipe")
                     if the LLM isn't configured or fails.
 2b. AGENT LOOP:     run the first query; then, if there aren't enough recipes yet,
                     agent_decide() shows Gemini what happened (how many fit, how many
                     were too slow / conflicted / unreadable, which queries were tried)
                     and GEMINI DECIDES the next action by calling a tool (native tool
                     calling): search_recipes(query) with a query it writes, or stop(). Code guardrails: at most MAX_SEARCHES searches,
                     no repeated queries, and every recipe still goes through the code
                     filters, so the agent steers the search but never decides safety.
 3. Search:          search.web_search() - blocked sites and duplicate pages removed.
 4. Scrape:          scrape.scrape_recipe() on all candidates, in parallel.
 5. Parse:           TODO - ingredients.parse_ingredients(). Filters work on the raw
                     ingredient lines meanwhile.
 6. HARD FILTERS:    filters.within_time() + filters.find_conflicts() on EVERY recipe.
                     Pure code. Never skip, never delegate to the LLM. Unknown cooking
                     time is blocked (we can't promise it fits).
 7. Rank:            ranking.score_recipe() (pantry overlap + similarity to favorites).
 8. Explain:         explain_fit() - ONE LLM call writes a one-line `why_it_fits` for all
                     the top recipes together (batched to save free-tier quota).
 9. Return:          RecommendResult(recipes, notes). Fewer than n comes with notes
                     explaining why, never a crash.

Set USE_FAKE_RECOMMEND=1 in .env to use the sample recipes instead (no API calls).
"""
import os
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from pydantic import BaseModel, Field

from . import db, filters, llm, preferences, ranking, scrape, search
from .models import Ingredient, PantryItem, RatedRecipe, Recipe, UserProfile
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
    # What the agent did, step by step (shown in the UI so the reasoning is visible).
    agent_steps: list[str] = Field(default_factory=list)
    # Set when the agent paused to ask the user something (human in the loop).
    question: "AgentQuestion | None" = None
    state: "SearchState | None" = None  # pass back to resume_search() with the answer


class _Tally(BaseModel):
    """Why candidates were dropped, so we can explain a short list."""
    unreadable: int = 0
    too_slow: int = 0
    no_time: int = 0
    conflicts: int = 0
    off_request: int = 0  # not the kind of food asked for (relevance check)


class AgentQuestion(BaseModel):
    """A question the agent asks the user mid-search (the ask_user tool)."""
    question: str
    options: list[str] = Field(default_factory=list)
    reason: str = ""


class SearchState(BaseModel):
    """Everything needed to pause a search and resume it after the user answers."""
    request: str
    max_minutes: int
    n: int
    tally: _Tally = Field(default_factory=_Tally)
    passing: list[Recipe] = Field(default_factory=list)
    adaptable: list[AdaptableRecipe] = Field(default_factory=list)
    disliked: dict[str, list[str]] = Field(default_factory=dict)
    reminders: dict[str, list[str]] = Field(default_factory=dict)
    seen: list[str] = Field(default_factory=list)  # normalized urls already scraped
    steps: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    plan: list[str] = Field(default_factory=list)
    tried: list[str] = Field(default_factory=list)
    ideas: list[str] = Field(default_factory=list)
    slow: list[Recipe] = Field(default_factory=list)  # dropped only for time: rechecked if more is allowed
    answers: list[str] = Field(default_factory=list)  # "question -> answer"
    asked: bool = False  # at most one question per search


RecommendResult.model_rebuild()


def recommend(request: str, max_minutes: int, n: int = 5) -> list[Recipe]:
    """Just the recipes (kept for callers that don't show notes)."""
    return recommend_with_notes(request, max_minutes, n).recipes


def recommend_with_notes(request: str, max_minutes: int, n: int = 5) -> RecommendResult:
    """Entry point for the UI: recipes plus messages explaining any shortfall."""
    if os.getenv("USE_FAKE_RECOMMEND", "0") == "1":
        return RecommendResult(recipes=fake_recipes(request, max_minutes, n))
    profile, favorites = db.get_profile(), db.list_favorites()
    # Concepts like "spicy food" -> jalapeño, cayenne... (one AI call, cached per item)
    terms = preferences.expand(profile.likes + profile.dislikes)
    plan = plan_search(request, max_minutes, profile, favorites)
    result = run_pipeline(
        request,
        max_minutes,
        n,
        profile=profile,
        pantry=db.list_pantry(),
        favorites=favorites,
        queries=plan.queries,
        ideas=plan.ideas,
        like_terms=[w for like in profile.likes for w in terms.get(like, [like])],
        dislike_terms={d: terms.get(d, [d]) for d in profile.dislikes},
        dislike_exceptions=preferences.cached_exceptions(profile.dislikes),
        fit_fn=None if plan.note else check_fit,
        # If the AI was unreachable for planning, don't keep calling it: follow the plan.
        decide_fn=None if plan.note else agent_decide,
    )
    if plan.note:
        result.notes.insert(0, plan.note)
    elif result.question is None:  # the AI is reachable: add a one-line reason to each recipe
        explain_fit(request, max_minutes, result.recipes, profile, db.list_pantry())
    return result


def resume_search(state: SearchState, answer: str) -> RecommendResult:
    """Continue a paused search with the user's answer to the agent's question."""
    profile, favorites = db.get_profile(), db.list_favorites()
    terms = preferences.cached_terms(profile.likes + profile.dislikes)
    result = run_pipeline(
        state.request,
        state.max_minutes,
        state.n,
        profile=profile,
        pantry=db.list_pantry(),
        favorites=favorites,
        like_terms=[w for like in profile.likes for w in terms.get(like, [like])],
        dislike_terms={d: terms.get(d, [d]) for d in profile.dislikes},
        dislike_exceptions=preferences.cached_exceptions(profile.dislikes),
        fit_fn=check_fit,
        decide_fn=agent_decide,
        resume=state,
        answer=answer,
    )
    if result.question is None:
        explain_fit(state.request, state.max_minutes, result.recipes, profile, db.list_pantry())
    return result


def build_queries(request: str, profile: UserProfile | None = None) -> list[str]:
    """Plain fallback queries (no LLM), in order. Later ones run only if needed.
    With a profile, the person's labels lead the query ("gluten-free kosher lasagna
    recipe"), so the search looks for versions they can eat."""
    request = request.strip()
    labels = _search_labels(profile) if profile else ""
    request = f"{labels} {request}".strip()
    return [f"{request} recipe", f"easy {request} dinner recipe"][:MAX_SEARCHES]


def _search_labels(profile: UserProfile) -> str:
    """Words that steer a web search toward safe recipes: "gluten-free", "kosher"..."""
    words = []
    for r in profile.restrictions:
        value = r.value.strip().lower()
        if r.type == "allergy":
            words.append(f"{value}-free")
        elif r.type == "diet" and filters.expand_terms(r):  # only diets we know
            words.append(value)
    return " ".join(dict.fromkeys(words))


# ------------------------------------------------------------ LLM queries
class QueryPlan(BaseModel):
    """What we ask the AI to return; validated by Pydantic.

    `ideas` comes FIRST in the schema on purpose: the model writes its brainstorm of
    dishes that fit the request before it writes the queries, and picks from it.
    """
    ideas: list[str] = Field(default_factory=list)  # well-known dishes that fit the request
    queries: list[str] = Field(min_length=1)  # extras are cut in _clean_queries, not rejected


class SearchPlan(BaseModel):
    """The plan the agent starts from."""
    ideas: list[str] = Field(default_factory=list)
    queries: list[str]
    note: str | None = None  # set when the AI couldn't be reached


_QUERY_PROMPT = """You write web search queries that find SINGLE recipe pages (one dish per page).

Request: {request}
Maximum total cooking time: {max_minutes} minutes
Allergies / diets / avoid: {restrictions}
Likes: {likes}
Dislikes: {dislikes}
Recipes they rated highly: {favorites}

Step 1, ideas: first think about what foods fit the request. List 6 to 8 WELL-KNOWN
dishes that most home cooks would recognize and that people commonly make for it
(e.g. "cozy winter breakfast": oatmeal, pancakes, shakshuka, frittata, baked French
toast, breakfast hash). Base the ideas on the REQUEST ONLY, not on their likes.
Match the TYPE of food asked for: a snack means small bites, finger food or treats
(e.g. "romantic date snack": chocolate-covered strawberries, cheese board, bruschetta,
stuffed dates), never a full main course; a dessert means sweets; a side means a side.
Prefer popular dishes over unusual ones; use an unusual ingredient only if the request
asks for it. Leave out dishes that clearly break the restrictions or take far longer
than the time limit. At most ONE idea may be chosen because of their likes.

Step 2, queries: write {k} different search queries for the best ideas, best first. Rules:
- THE REQUEST COMES FIRST. Every query must be a dish that clearly answers the request.
  If the request is a holiday, occasion or cuisine (e.g. "Hanukkah", "Thanksgiving",
  "Thai"), choose dishes traditionally made for it (e.g. Hanukkah: latkes, brisket,
  sufganiyot), and keep the occasion's name in the query when it helps the search.
- Use likes and favorites only to choose AMONG dishes that fit the request; never
  replace the request with a liked food. At most one query may feature a liked
  ingredient, and only if that dish still fits the request.
- Each names ONE specific dish, e.g. "honey garlic chicken thighs recipe".
- Make the dishes DIFFERENT KINDS from each other (e.g. for "chocolate": brownies, then
  pancakes, then pudding), never two variations of the same dish.
- Each ends with the word "recipe".
- Lean toward dishes doable in the time limit.
- Respect allergies, diets and dislikes (e.g. add "vegetarian" or "nut-free" when relevant).
- Never write list-style queries ("best", "ideas", "roundup", "easy recipes for").
- Keep each under 10 words."""


def suggest_queries(
    request: str, max_minutes: int, profile: UserProfile, favorites: list[RatedRecipe]
) -> tuple[list[str], str | None]:
    """Just the queries and note (see plan_search for the dish ideas too)."""
    plan = plan_search(request, max_minutes, profile, favorites)
    return plan.queries, plan.note


def plan_search(
    request: str, max_minutes: int, profile: UserProfile, favorites: list[RatedRecipe]
) -> SearchPlan:
    """Ask Gemini for specific search queries (one LLM call).

    Specific dish names find single recipe pages instead of "best of" list pages,
    which can't be scraped. This only steers the SEARCH: every recipe found still
    goes through the code filters, so a bad query can never let an allergen through.
    The model first brainstorms well-known dishes that fit the request (ideas), then
    writes queries for the best ones; the agent later picks from the same ideas.
    The note is set when we had to fall back.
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
        return SearchPlan(
            queries=build_queries(request, profile),
            note="Couldn't reach the AI for search ideas, so used a basic search.",
        )
    ideas = list(dict.fromkeys(" ".join(i.split())[:60] for i in plan.ideas if i.strip()))[:8]
    ideas = [i for i in ideas if not breaks_restrictions(i, profile, request)]
    queries = [q for q in _clean_queries(plan.queries) if not breaks_restrictions(q, profile, request)]
    return SearchPlan(ideas=ideas, queries=queries or build_queries(request, profile))


def breaks_restrictions(text: str, profile: UserProfile, request: str = "") -> bool:
    """True if a dish name or search query itself names something the person can't
    eat (e.g. "shrimp skewers" for kosher). Same code rules as the recipe filter; it
    only saves wasted searches, since every recipe found is still checked.

    Words from the person's own request never count: if they ask for "lasagna" with a
    gluten allergy, the search must look for a safe lasagna, not give up."""
    probe = Recipe(url="about:query", title=text, ingredients=[Ingredient(raw=text)])
    asked = request.lower()
    return any(
        c.hard and not (c.term and filters.contains_term(asked, c.term))
        for c in filters.find_conflict_details(probe, profile)
    )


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


# ------------------------------------------------------------ the agent's decision
class AgentContext(BaseModel):
    """Everything the agent sees after a search round."""
    request: str
    max_minutes: int
    wanted: int
    restrictions: list[str]
    tried: list[str]  # queries already searched
    found: list[str]  # titles of recipes that fit so far
    # How many of them are DIFFERENT kinds of dish. Only one per kind is shown
    # (ranking.pick_diverse), so 6 fits of 3 kinds show 3 recipes. None = all different.
    kinds: int | None = None
    too_slow: int
    no_time: int
    conflicts: int
    unreadable: int
    off_request: int = 0  # recipes that weren't the kind of food asked for
    planned: list[str]  # remaining queries from the original plan (suggestions)
    searches_left: int
    ideas: list[str] = Field(default_factory=list)  # well-known dishes that fit (from planning)
    likes: list[str] = Field(default_factory=list)
    dislikes: list[str] = Field(default_factory=list)
    answers: list[str] = Field(default_factory=list)  # the user's answers so far
    can_ask: bool = False  # True if the agent may still ask the user (once per search)


class AgentDecision(BaseModel):
    """The agent's choice, whichever tool it called (used by the loop and tests)."""
    action: Literal["search", "stop", "ask"]
    query: str | None = None  # required when action == "search"
    reason: str = ""  # one short sentence, shown to the user
    question: str | None = None  # when action == "ask"
    options: list[str] = Field(default_factory=list)  # when action == "ask"


# The agent's tools (native tool calling). Each tool's arguments are a Pydantic
# model; its JSON schema is what the LLM sees. The LLM only CHOOSES a tool: the
# loop in run_pipeline() runs it, inside the code's guardrails.
class SearchRecipesArgs(BaseModel):
    query: str = Field(description='One NEW, specific search query ending in "recipe".')
    reason: str = Field(description="One sentence a user would understand: why search again.")


class StopArgs(BaseModel):
    reason: str = Field(description="One sentence a user would understand: why stop now.")


class AskUserArgs(BaseModel):
    question: str = Field(description="One short, friendly question for the user.")
    options: list[str] = Field(
        description="2 to 4 short answers the user can click, e.g. 'Allow 45 minutes'. "
        "If an answer changes the time limit, include the number of minutes."
    )
    reason: str = Field(description="One sentence: why you need their input.")


AGENT_TOOLS = [
    llm.ToolSpec(
        "search_recipes",
        "Run one more web search for recipe pages. Use it when another search is likely "
        "to find more recipes that fit the time limit and restrictions.",
        SearchRecipesArgs,
    ),
    llm.ToolSpec(
        "stop",
        "Stop searching and show what was found. Use it when more searching is unlikely to help.",
        StopArgs,
    ),
]

ASK_USER_TOOL = llm.ToolSpec(
    "ask_user",
    "Pause and ask the user ONE question when their answer would clearly change what you "
    "search for: e.g. most recipes were too slow (offer a longer time limit), the request is "
    "ambiguous, or few results match it. Never ask to relax allergies or diets.",
    AskUserArgs,
)


_AGENT_PROMPT = """You are a recipe-search agent. Decide the NEXT action.

Goal: find {wanted} recipes for "{request}" that take at most {max_minutes} minutes.
The person's restrictions: {restrictions}
They like: {likes}. They dislike: {dislikes}.
Well-known dishes that fit the request (from planning): {ideas}

So far ({searches_left} searches left):
- Queries tried: {tried}
- Recipes that fit ({n_found}, of {n_kinds} different kinds of dish): {found}
  Only ONE recipe per kind of dish is shown, so the goal is {wanted} DIFFERENT kinds.
  {kinds_note}
- Dropped: {too_slow} took too long, {no_time} had no cooking time listed,
  {conflicts} conflicted with restrictions, {unreadable} pages weren't single recipes,
  {off_request} didn't match the request (wrong type of food).
- Unused queries from the original plan: {planned}

Call exactly ONE tool:
- search_recipes with a NEW query, if another search is likely to find more recipes
  that fit. Learn from what was dropped: if many were too slow, ask for quicker dishes
  ("15 minute ...", "quick ..."); if many conflicted, name the restriction
  ("gluten-free ...", "vegetarian ..."); if many pages weren't recipes, name ONE
  specific dish. If the recipes found so far are all the same kind of dish (e.g. several
  mug cakes), search for a clearly DIFFERENT kind. Never repeat a tried query. End the query with "recipe".
  Pick the dish like a friend who knows what people enjoy: prefer an untried dish from
  the list above, or another POPULAR, familiar dish that fits the request. Stay within
  the TYPE of food asked for (a snack request means snacks, never a main course). Use
  their likes only to choose among dishes that already fit; if many results "didn't
  match the request", search for a dish that is more clearly that type of food.
  Avoid obscure dishes or unusual ingredients (e.g. millet porridge for a breakfast
  request) unless the request asks for them. Keep the request's theme in the query.
- stop, if more searching is unlikely to help. Count only DIFFERENT kinds of dish
  toward the goal: several fits of the same kind are not a reason to stop.
{ask_rule}Their answers so far: {answers}
Either way, give a one-sentence reason a user would understand."""


def _kinds(ctx: AgentContext) -> int:
    """Different kinds of dish found so far (all of them if the caller didn't say)."""
    return len(ctx.found) if ctx.kinds is None else ctx.kinds


def _ask_hint(ctx: AgentContext) -> str:
    """A nudge computed by code: point out when the time limit is clearly the problem."""
    other = ctx.no_time + ctx.conflicts + ctx.unreadable + ctx.off_request
    if len(ctx.found) < ctx.wanted // 2 + 1 and ctx.too_slow >= 5 and ctx.too_slow >= other:
        return (
            f"  Hint: the time limit looks like the main problem ({ctx.too_slow} recipes were too "
            f"slow for {ctx.max_minutes} minutes, only {len(ctx.found)} fit). Asking is likely best.\n"
        )
    return ""


def agent_decide(ctx: AgentContext) -> AgentDecision:
    """One LLM call with native tool calling: the agent looks at what happened and
    calls search_recipes or stop. Raises llm.LLMError if no valid tool call comes
    back; the loop then falls back to the query plan."""
    prompt = _AGENT_PROMPT.format(
        wanted=ctx.wanted,
        request=ctx.request,
        max_minutes=ctx.max_minutes,
        restrictions=", ".join(ctx.restrictions) or "none",
        searches_left=ctx.searches_left,
        tried="; ".join(ctx.tried),
        n_found=len(ctx.found),
        n_kinds=_kinds(ctx),
        kinds_note=(
            f"So far that is {_kinds(ctx)} of the {ctx.wanted} needed."
            if _kinds(ctx) < ctx.wanted else "That is enough different dishes."
        ),
        found="; ".join(ctx.found) or "none",
        too_slow=ctx.too_slow,
        no_time=ctx.no_time,
        conflicts=ctx.conflicts,
        unreadable=ctx.unreadable,
        off_request=ctx.off_request,
        planned="; ".join(ctx.planned) or "none",
        ideas="; ".join(ctx.ideas) or "none",
        likes=", ".join(ctx.likes) or "none",
        dislikes=", ".join(ctx.dislikes) or "none",
        answers="; ".join(ctx.answers) or "none",
        ask_rule=(
            "- ask_user, when the user's answer would clearly change the outcome. It is the BEST\n"
            "  choice when little or nothing fits and the time limit is the main problem: offer\n"
            "  e.g. 'Allow 45 minutes', 'Allow 60 minutes', 'Keep it quick (try something else)'.\n"
            "  Also good when the request is ambiguous. You can ask only once.\n"
            "  Never ask to relax allergies or diets.\n"
            + _ask_hint(ctx)
            if ctx.can_ask else ""
        ),
    )
    tools = AGENT_TOOLS + ([ASK_USER_TOOL] if ctx.can_ask else [])
    name, args = llm.chat_tools([{"role": "user", "content": prompt}], tools)
    if name == "search_recipes":
        return AgentDecision(action="search", query=args.query, reason=args.reason)
    if name == "ask_user":
        return AgentDecision(action="ask", question=args.question, options=args.options, reason=args.reason)
    return AgentDecision(action="stop", reason=args.reason)


def _next_query(
    decide_fn: Callable[[AgentContext], AgentDecision] | None,
    ctx: AgentContext,
    plan: list[str],
) -> tuple[str | None, str, AgentQuestion | None]:
    """Ask the agent (or follow the plan). Returns (next query or None, step text,
    question or None). Code guardrails: a missing/repeated query falls back to the
    plan; a second question, or one without at least 2 options, is not allowed."""
    tried = {q.lower() for q in ctx.tried}

    def from_plan(why: str) -> tuple[str | None, str, None]:
        while plan:
            q = plan.pop(0)
            if q.lower() not in tried:
                return q, f"{why} Searching the next planned query: '{q}'.", None
        return None, f"{why} No planned searches left, so stopping.", None

    if decide_fn is None:
        return from_plan("Not enough recipes yet.")
    try:
        d = decide_fn(ctx)
    except Exception:
        return from_plan("The AI agent couldn't be reached.")
    reason = d.reason.strip() or "No reason given."
    if d.action == "stop":
        return None, f"🤖 Agent decided to stop: {reason}", None
    if d.action == "ask":
        options = [" ".join(o.split())[:60] for o in d.options if o.strip()][:4]
        question = " ".join((d.question or "").split())[:200]
        if not ctx.can_ask or not question or len(options) < 2:
            return from_plan("🤖 Agent wanted to ask you something, but it can only ask once, with clear options.")
        return None, f"🤖 Agent paused to ask you: {question}", AgentQuestion(
            question=question, options=options, reason=reason
        )
    cleaned = _clean_queries([d.query or ""])
    if not cleaned or cleaned[0].lower() in tried:
        return from_plan(f"🤖 Agent wanted to search again ({reason}) but didn't give a new query.")
    q = cleaned[0]
    if q in plan:
        plan.remove(q)
    return q, f"🤖 Agent: {reason} Searching '{q}'.", None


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
    decide_fn: Callable[[AgentContext], AgentDecision] | None = None,
    ideas: list[str] | None = None,
    like_terms: list[str] | None = None,
    dislike_terms: dict[str, list[str]] | None = None,
    dislike_exceptions: dict[str, list[str]] | None = None,
    fit_fn: Callable[[str, list[Recipe]], list[bool]] | None = None,
    resume: SearchState | None = None,
    answer: str | None = None,
) -> RecommendResult:
    """Steps 2b-9. Takes everything it needs as arguments so tests can pass fakes
    instead of hitting the network, the database or the LLM.

    decide_fn: the agent. None = just follow the query plan in order.
    If the agent asks the user a question, the result carries `question` and `state`;
    call again with resume=state and answer=<their answer> to continue."""
    search_fn = search_fn or (lambda q: search.web_search(q, max_results=RESULTS_PER_SEARCH))
    scrape_fn = scrape_fn or scrape.scrape_recipe

    if resume is None:
        st = SearchState(
            request=request,
            max_minutes=max_minutes,
            n=n,
            plan=list(queries or build_queries(request, profile)),
            ideas=ideas or [],
            notes=[
                f"Can't check the diet '{r.value}' yet, so these results may not fit it."
                for r in filters.unsupported_restrictions(profile)
            ],
        )
        if st.ideas:
            st.steps.append("🤖 Ideas that fit your request: " + ", ".join(st.ideas) + ".")
    else:
        st = resume.model_copy(deep=True)

    def accept(candidates: list[Recipe]) -> None:
        """Recipes within the time limit: code safety checks, then the relevance check."""
        round_ok: list[tuple[Recipe, list[filters.Conflict]]] = []
        for recipe in candidates:
            conflicts = filters.find_conflict_details(
                recipe, profile, dislike_terms=dislike_terms, dislike_exceptions=dislike_exceptions
            )
            if any(c.hard for c in conflicts):
                st.tally.conflicts += 1
                if all(c.adaptable for c in conflicts):
                    st.adaptable.append(AdaptableRecipe(recipe=recipe, conflicts=conflicts))
            else:
                round_ok.append((recipe, conflicts))
        # Relevance (soft, AI): is it the kind of food asked for? Safety was decided above, in code.
        fits = fit_fn(st.request, [r for r, _ in round_ok]) if (fit_fn and round_ok) else [True] * len(round_ok)
        for (recipe, conflicts), ok in zip(round_ok, fits):
            if not ok:
                st.tally.off_request += 1
                continue
            st.passing.append(recipe)
            # only soft conflicts: keep it, but label it
            if dl := sorted({c.value for c in conflicts if c.kind == "dislike"}):
                st.disliked[recipe.url] = dl
            if rm := list(dict.fromkeys(c.message for c in conflicts if c.kind == "choose-option")):
                st.reminders[recipe.url] = rm

    def after_round() -> tuple[str | None, AgentQuestion | None]:
        """Stop, or let the agent choose: search again, stop, or ask the user."""
        if len(st.passing) >= st.n:
            if len(ranking.distinct_kinds(st.passing, st.n, st.request)) >= st.n:
                st.steps.append(f"Found {len(st.passing)} that fit (wanted {st.n}), so stopping.")
                return None, None  # enough different dishes: don't spend another search credit
            st.steps.append(
                f"{len(st.passing)} fit but too many are the same kind of dish, so looking for more variety."
            )
        if len(st.tried) >= MAX_SEARCHES:
            st.steps.append(f"Reached the limit of {MAX_SEARCHES} searches, so stopping.")
            return None, None
        ctx = AgentContext(
            request=st.request,
            max_minutes=st.max_minutes,
            wanted=st.n,
            restrictions=[f"{r.type}: {r.value}" for r in profile.restrictions],
            tried=st.tried,
            found=[r.title for r in st.passing],
            kinds=len(ranking.distinct_kinds(st.passing, len(st.passing), st.request)),
            too_slow=st.tally.too_slow,
            no_time=st.tally.no_time,
            conflicts=st.tally.conflicts,
            unreadable=st.tally.unreadable,
            off_request=st.tally.off_request,
            planned=st.plan,
            searches_left=MAX_SEARCHES - len(st.tried),
            ideas=st.ideas,
            likes=profile.likes,
            dislikes=profile.dislikes,
            answers=st.answers,
            can_ask=not st.asked,
        )
        q, step, question = _next_query(decide_fn, ctx, st.plan)
        st.steps.append(step)
        return q, question

    if resume is None:
        query: str | None = st.plan.pop(0) if st.plan else None
    else:
        # Human in the loop: the user's answer becomes an observation for the agent.
        if answer and answer.strip():
            answer = " ".join(answer.split())[:200]
            asked = st.answers.pop() if st.answers and st.answers[-1].endswith("-> ?") else "?"
            st.answers.append(asked.replace("-> ?", f"-> {answer}"))
            st.steps.append(f"🙋 You answered: {answer}")
            new_limit = _minutes_in(answer)
            if new_limit and new_limit > st.max_minutes:
                st.max_minutes = new_limit
                st.steps.append(f"Time limit raised to {new_limit} minutes, so rechecking recipes that were too slow.")
                ok_now = [r for r in st.slow if r.total_minutes is not None and r.total_minutes <= new_limit]
                st.slow = [r for r in st.slow if r not in ok_now]
                st.tally.too_slow -= len(ok_now)
                accept(ok_now)
        query, question = after_round()
        if question:  # cannot happen (one question per search), but never loop
            query = None

    while query and len(st.tried) < MAX_SEARCHES:
        if breaks_restrictions(query, profile, st.request):  # e.g. the agent suggested shrimp for kosher
            st.steps.append(f"Skipped '{query}': it names something your restrictions don't allow.")
            st.tried.append(query)  # not searched, but never suggested again
            query = next((q for q in st.plan if q.lower() not in {t.lower() for t in st.tried}), None)
            if query:
                st.plan.remove(query)
            continue
        st.tried.append(query)
        before, fit_before = st.tally.model_copy(), len(st.passing)
        try:
            hits = search_fn(query)
        except search.SearchError as e:
            st.notes.append(f"Web search failed: {e}")
            st.steps.append(f"Search '{query}' failed, so stopping.")
            break
        urls = [h.url for h in hits if normalize_url(h.url) not in st.seen]
        st.seen += [normalize_url(u) for u in urls]
        in_time: list[Recipe] = []
        for recipe in _scrape_all(urls, scrape_fn):
            if recipe is None:
                st.tally.unreadable += 1
            elif recipe.total_minutes is None:
                st.tally.no_time += 1
            elif not filters.within_time(recipe, st.max_minutes):
                st.tally.too_slow += 1
                st.slow.append(recipe)
            else:
                in_time.append(recipe)
        accept(in_time)
        st.steps.append(_round_summary(query, len(st.passing) - fit_before, before, st.tally))
        query, question = after_round()
        if question:
            st.asked = True
            st.answers.append(f"{question.question} -> ?")
            return _finish(st, pantry, favorites, like_terms, question)

    return _finish(st, pantry, favorites, like_terms, None)


def _minutes_in(answer: str) -> int | None:
    """A time limit named in the user's answer: "Allow 45 minutes", "1 hour", "an hour"."""
    text = answer.lower()
    if m := re.search(r"(\d{1,3})\s*(?:min|mins|minute|minutes)\b", text):
        return min(int(m.group(1)), 240)
    if m := re.search(r"(\d(?:\.5)?)\s*(?:h|hr|hrs|hour|hours)\b", text):
        return min(int(float(m.group(1)) * 60), 240)
    if re.search(r"\b(?:an|one)\s+hour\b", text):
        return 60
    return None


def _finish(
    st: SearchState,
    pantry: list[PantryItem],
    favorites: list[RatedRecipe],
    like_terms: list[str] | None,
    question: AgentQuestion | None,
) -> RecommendResult:
    """Rank what was found; if the agent asked something, include the question and the
    state needed to resume."""
    def score(r: Recipe) -> float:
        return ranking.score_recipe(r, pantry, favorites, like_terms)

    # Recipes without dislikes first, then by score; then spread across kinds of dish.
    ranked = sorted(st.passing, key=lambda r: (r.url in st.disliked, -score(r)))
    top = ranking.pick_diverse(ranked, st.n, st.request)
    notes = list(st.notes)
    if len(top) < st.n and question is None:
        notes.append(_shortfall_message(len(top), st.n, st.max_minutes, st.tally))
    # Fewest swaps first (less to change = more likely to work), then best score.
    adaptable = sorted(st.adaptable, key=lambda a: (len(a.conflicts), -score(a.recipe)))
    return RecommendResult(
        recipes=top,
        notes=notes,
        adaptable=adaptable[:MAX_ADAPTABLE],
        dislikes={r.url: st.disliked[r.url] for r in top if r.url in st.disliked},
        reminders={r.url: st.reminders[r.url] for r in top if r.url in st.reminders},
        agent_steps=list(st.steps),
        question=question,
        state=st if question else None,
    )


# ------------------------------------------------------------ is it the food they asked for?
class _FitVerdict(BaseModel):
    number: int
    fits: bool


class _FitVerdicts(BaseModel):
    verdicts: list[_FitVerdict] = Field(default_factory=list)


_FIT_PROMPT = """Someone asked a recipe app for: "{request}"

For each recipe below, answer fits=true if it is the KIND of food they asked for, or
fits=false if it is clearly not (e.g. a main course or a marinade for a "snack" request,
a soup for a "dessert" request). Judge the type of food, not taste or diet.
When unsure, answer true.

Recipes:
{recipes}"""


def check_fit(request: str, recipes: list[Recipe]) -> list[bool]:
    """ONE batched LLM call: is each recipe the kind of food that was asked for?
    Relevance only (safety is code). Fails open: if the AI fails or skips one,
    that recipe counts as fitting."""
    if not recipes:
        return []
    lines = "\n".join(
        f"{i}. {r.title} ({r.total_minutes} min). Ingredients: {'; '.join(x.raw for x in r.ingredients[:6])}"
        for i, r in enumerate(recipes, 1)
    )
    try:
        reply = llm.chat_json(
            [{"role": "user", "content": _FIT_PROMPT.format(request=request.strip(), recipes=lines)}],
            _FitVerdicts,
        )
    except Exception:
        return [True] * len(recipes)
    verdict = {v.number: v.fits for v in reply.verdicts}
    return [verdict.get(i, True) for i in range(1, len(recipes) + 1)]


# ------------------------------------------------------------ why each recipe fits
class FitReason(BaseModel):
    number: int  # the recipe's number in the prompt (1, 2, ...)
    why: str


class FitReasons(BaseModel):
    reasons: list[FitReason] = Field(default_factory=list)


_EXPLAIN_PROMPT = """For each recipe below, write ONE short, friendly sentence (under 20 words)
on why it fits this person's request.

Request: "{request}" (at most {max_minutes} minutes)
Their likes: {likes}
Already in their pantry: {pantry}

Recipes:
{recipes}

Rules:
- Mention the most relevant reason: how it matches the request, its cooking time,
  a liked ingredient, or pantry items they already have.
- Only use facts from the recipe lines above. Do not invent ingredients or times.
- Never promise it is safe for allergies or a diet (the app checks those separately).
- Return one reason per recipe number."""


def explain_fit(
    request: str,
    max_minutes: int,
    recipes: list[Recipe],
    profile: UserProfile,
    pantry: list[PantryItem],
) -> None:
    """Fill in each recipe's `why_it_fits` with ONE batched LLM call.

    Purely a nice-to-have: if the AI fails or skips a recipe, that recipe just has
    no reason shown. It never changes which recipes are shown (safety is code).
    """
    if not recipes:
        return
    lines = []
    for i, r in enumerate(recipes, 1):
        have, _ = ranking.split_by_pantry(r, pantry)
        ingredients = "; ".join(ing.raw for ing in r.ingredients[:8])
        lines.append(
            f"{i}. {r.title} ({r.total_minutes} min). Ingredients: {ingredients}. "
            f"From their pantry: {', '.join(ing.raw for ing in have[:4]) or 'none'}"
        )
    prompt = _EXPLAIN_PROMPT.format(
        request=request.strip(),
        max_minutes=max_minutes,
        likes=", ".join(profile.likes) or "none",
        pantry=", ".join(p.name for p in pantry[:15]) or "nothing listed",
        recipes="\n".join(lines),
    )
    try:
        reply = llm.chat_json([{"role": "user", "content": prompt}], FitReasons)
    except Exception:
        return  # no reasons this time; the recipes still show
    for reason in reply.reasons:
        why = " ".join(reason.why.split())[:180]
        if 1 <= reason.number <= len(recipes) and why:
            recipes[reason.number - 1].why_it_fits = why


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


def _round_summary(query: str, fit: int, before: _Tally, after: _Tally) -> str:
    """One line describing a search round, e.g. for the "how the agent searched" box."""
    dropped = {
        "too slow": after.too_slow - before.too_slow,
        "no time listed": after.no_time - before.no_time,
        "conflicted with your profile": after.conflicts - before.conflicts,
        "not a recipe page": after.unreadable - before.unreadable,
        "not a match for your request": after.off_request - before.off_request,
    }
    parts = [f"{k}: {v}" for k, v in dropped.items() if v]
    return f"Searched '{query}': {fit} fit" + (f" ({', '.join(parts)})." if parts else ".")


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
    if t.off_request:
        reasons.append(f"{t.off_request} weren't the kind of food you asked for")
    why = (" Skipped: " + "; ".join(reasons) + ".") if reasons else ""
    tip = " Try a longer time limit or a broader request." if t.too_slow or t.no_time else ""
    return f"Found {found} of {n} recipes.{why}{tip}"
