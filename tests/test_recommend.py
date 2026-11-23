"""The recommend() pipeline with fake search and scrape: no network, no keys."""
import pytest

from core import recommend
from core.models import PantryItem, Restriction, UserProfile
from core.search import SearchError, SearchHit

from .helpers import make_recipe

PAGES = {
    "https://a.com/fast": make_recipe("Fast Salmon", 20, ["2 salmon fillets", "1 lemon"], "https://a.com/fast"),
    "https://b.com/slow": make_recipe("Slow Stew", 90, ["1 kg beef"], "https://b.com/slow"),
    "https://c.com/nuts": make_recipe("Pesto Pasta", 15, ["200 g pasta", "3 tbsp pesto"], "https://c.com/nuts"),
    "https://d.com/notime": make_recipe("Mystery Dish", None, ["1 cup rice"], "https://d.com/notime"),
    "https://e.com/garlic": make_recipe("Garlic Rice", 25, ["1 cup rice", "3 cloves garlic"], "https://e.com/garlic"),
    "https://f.com/list": None,  # e.g. a 'best recipes' list page
}


def fake_search(urls):
    calls = []

    def search_fn(query):
        calls.append(query)
        return [SearchHit(title="", url=u) for u in urls]

    return search_fn, calls


def scrape_fn(url):
    return PAGES[url]


def run(profile=None, pantry=(), max_minutes=30, n=5, search_fn=None):
    search_fn = search_fn or fake_search(list(PAGES))[0]
    return recommend.run_pipeline(
        "dinner", max_minutes, n,
        profile=profile or UserProfile(), pantry=list(pantry), favorites=[],
        search_fn=search_fn, scrape_fn=scrape_fn,
    )


def test_only_recipes_within_time_are_returned():
    result = run(max_minutes=30)
    titles = {r.title for r in result.recipes}
    assert "Slow Stew" not in titles
    assert "Mystery Dish" not in titles  # unknown time is blocked, not guessed
    assert all(r.total_minutes <= 30 for r in result.recipes)


def test_nut_allergy_blocks_hidden_nuts():
    profile = UserProfile(restrictions=[Restriction(type="allergy", value="nuts")])
    titles = {r.title for r in run(profile=profile).recipes}
    assert "Pesto Pasta" not in titles
    assert titles == {"Fast Salmon", "Garlic Rice"}


def test_pantry_ranks_recipes_you_can_make_first():
    result = run(pantry=[PantryItem(name="rice"), PantryItem(name="garlic")])
    assert result.recipes[0].title == "Garlic Rice"


def test_shortfall_explains_why():
    result = run(max_minutes=30)
    msg = result.notes[-1]
    assert msg.startswith("Found 3 of 5")
    assert "longer than 30 minutes" in msg
    assert "didn't list a cooking time" in msg
    assert "weren't readable" in msg


def test_second_search_only_when_first_is_not_enough():
    search_fn, calls = fake_search(list(PAGES))
    run(n=2, search_fn=search_fn)
    assert len(calls) == 1  # 3 recipes passed, 2 wanted: no extra credit spent

    search_fn, calls = fake_search(list(PAGES))
    run(n=5, search_fn=search_fn)
    assert len(calls) == len(recommend.build_queries("dinner"))


def test_same_page_from_second_search_is_not_scraped_again():
    scraped = []

    def counting_scrape(url):
        scraped.append(url)
        return PAGES[url]

    recommend.run_pipeline(
        "dinner", 30, 5, profile=UserProfile(), pantry=[], favorites=[],
        search_fn=fake_search(list(PAGES))[0], scrape_fn=counting_scrape,
    )
    assert sorted(scraped) == sorted(PAGES)  # each page once, despite 2 searches


def test_search_failure_gives_message_not_crash():
    def broken(query):
        raise SearchError("quota exceeded")

    result = run(search_fn=broken)
    assert result.recipes == []
    assert any("Web search failed" in n for n in result.notes)


def test_crashing_scraper_on_one_page_does_not_break_search():
    def flaky(url):
        if url == "https://a.com/fast":
            raise RuntimeError("boom")
        return PAGES[url]

    result = recommend.run_pipeline(
        "dinner", 30, 5, profile=UserProfile(), pantry=[], favorites=[],
        search_fn=fake_search(list(PAGES))[0], scrape_fn=flaky,
    )
    assert {r.title for r in result.recipes} == {"Pesto Pasta", "Garlic Rice"}


def test_unsupported_diet_is_surfaced():
    profile = UserProfile(restrictions=[Restriction(type="diet", value="keto")])
    assert any("keto" in n for n in run(profile=profile).notes)


def test_fake_mode_uses_sample_recipes(monkeypatch):
    monkeypatch.setenv("USE_FAKE_RECOMMEND", "1")
    assert len(recommend.recommend_with_notes("fish", 30).recipes) == 5


# ---------------------------------------------------------------- LLM queries
def _profile():
    return UserProfile(
        restrictions=[Restriction(type="allergy", value="peanut")], likes=["lemon"], dislikes=["olives"]
    )


def test_llm_queries_are_used_and_cleaned(monkeypatch):
    sent = {}

    def fake_chat_json(messages, schema, **kw):
        sent["prompt"] = messages[0]["content"]
        return schema(queries=["  Lemon garlic chicken thighs recipe ", "lemon garlic chicken thighs recipe",
                               '"crispy chicken thighs"', "", "a", "b"])

    monkeypatch.setattr(recommend.llm, "chat_json", fake_chat_json)
    queries, note = recommend.suggest_queries("chicken thighs", 30, _profile(), [])
    assert note is None
    # trimmed, duplicate dropped, "recipe" added, empty dropped, capped at MAX_SEARCHES
    assert queries == ["Lemon garlic chicken thighs recipe", "crispy chicken thighs recipe", "a recipe"]
    # the prompt carries the context the LLM needs
    for word in ("chicken thighs", "30 minutes", "allergy: peanut", "lemon", "olives"):
        assert word in sent["prompt"]


def test_llm_failure_falls_back_to_plain_queries(monkeypatch):
    def broken(*a, **kw):
        raise recommend.llm.LLMError("rate limited")

    monkeypatch.setattr(recommend.llm, "chat_json", broken)
    queries, note = recommend.suggest_queries("tacos", 30, UserProfile(), [])
    assert queries == recommend.build_queries("tacos")
    assert "basic search" in note


def test_pipeline_runs_given_queries_in_order_and_stops_early():
    search_fn, calls = fake_search(list(PAGES))
    recommend.run_pipeline(
        "dinner", 30, 2, profile=UserProfile(), pantry=[], favorites=[],
        search_fn=search_fn, scrape_fn=scrape_fn, queries=["first recipe", "second recipe", "third recipe"],
    )
    assert calls == ["first recipe"]


def test_llm_query_cannot_bypass_allergy_filter():
    """Even if the LLM suggests a nutty dish, the code filter still blocks it."""
    profile = UserProfile(restrictions=[Restriction(type="allergy", value="tree nut")])
    result = recommend.run_pipeline(
        "pasta", 30, 5, profile=profile, pantry=[], favorites=[],
        search_fn=fake_search(["https://c.com/nuts"])[0], scrape_fn=scrape_fn,
        queries=["basil pesto pasta recipe"],
    )
    assert result.recipes == []


# ---------------------------------------------------------------- adaptable recipes
def test_blocked_but_swappable_recipe_is_offered_as_adaptable():
    profile = UserProfile(restrictions=[Restriction(type="allergy", value="nuts")])
    result = run(profile=profile)
    assert "Pesto Pasta" not in {r.title for r in result.recipes}  # never in the main list
    (a,) = result.adaptable
    assert a.recipe.title == "Pesto Pasta"
    assert [c.line for c in a.conflicts] == ["3 tbsp pesto"]


def test_title_only_conflict_is_not_offered_for_adapting():
    page = make_recipe("Peanut Noodles", 15, ["200 g noodles"], "https://p.com/n")
    profile = UserProfile(restrictions=[Restriction(type="allergy", value="peanut")])
    result = recommend.run_pipeline(
        "noodles", 30, 5, profile=profile, pantry=[], favorites=[],
        search_fn=fake_search([page.url])[0], scrape_fn=lambda u: page, queries=["q recipe"],
    )
    assert result.recipes == [] and result.adaptable == []


def test_too_slow_recipes_are_not_adaptable():
    profile = UserProfile(restrictions=[Restriction(type="diet", value="vegetarian")])
    result = run(profile=profile, max_minutes=30)
    assert "Slow Stew" not in {a.recipe.title for a in result.adaptable}


# ---------------------------------------------------------------- soft dislikes
def test_dislikes_do_not_remove_recipes_but_rank_them_lower_and_label_them():
    profile = UserProfile(dislikes=["lemon"])
    result = run(profile=profile)
    titles = [r.title for r in result.recipes]
    assert "Fast Salmon" in titles  # contains lemon, still shown
    assert titles[-1] == "Fast Salmon"  # but after recipes without dislikes
    assert result.dislikes == {"https://a.com/fast": ["lemon"]}


def test_dislike_plus_allergy_is_still_removed():
    profile = UserProfile(dislikes=["pasta"], restrictions=[Restriction(type="allergy", value="nuts")])
    result = run(profile=profile)
    assert "Pesto Pasta" not in {r.title for r in result.recipes}


def test_or_choice_recipe_is_shown_with_reminder():
    page = make_recipe("Aglio e Olio", 20, ["1 lb spaghetti (regular or gluten-free)", "4 cloves garlic"], "https://g.com/a")
    profile = UserProfile(restrictions=[Restriction(type="allergy", value="gluten")])
    result = recommend.run_pipeline(
        "pasta", 30, 5, profile=profile, pantry=[], favorites=[],
        search_fn=fake_search([page.url])[0], scrape_fn=lambda u: page, queries=["q recipe"],
    )
    assert [r.title for r in result.recipes] == ["Aglio e Olio"]
    assert "use the gluten-free option" in result.reminders[page.url][0]
    assert result.dislikes == {}


# ---------------------------------------------------------------- the agent loop
def _agent(*decisions):
    """A fake agent that returns the given decisions in order and records what it saw."""
    seen = []
    queue = list(decisions)

    def decide(ctx):
        seen.append(ctx)
        return queue.pop(0)

    return decide, seen


def _run_agent(decide_fn, n=5, queries=("plan one recipe", "plan two recipe"), search_fn=None, profile=None):
    search_fn = search_fn or fake_search(list(PAGES))[0]
    return recommend.run_pipeline(
        "dinner", 30, n, profile=profile or UserProfile(), pantry=[], favorites=[],
        search_fn=search_fn, scrape_fn=scrape_fn, queries=list(queries), decide_fn=decide_fn,
    )


def test_agent_chooses_its_own_next_query():
    search_fn, calls = fake_search(list(PAGES))
    decide, _ = _agent(
        recommend.AgentDecision(action="search", query="15 minute salmon", reason="Most were too slow."),
        recommend.AgentDecision(action="stop", reason="Unlikely to find more."),
    )
    result = _run_agent(decide, search_fn=search_fn)
    assert calls == ["plan one recipe", "15 minute salmon recipe"]  # the agent's query, not the plan's
    assert any("Most were too slow" in s for s in result.agent_steps)


def test_agent_can_stop_early():
    search_fn, calls = fake_search(list(PAGES))
    decide, _ = _agent(recommend.AgentDecision(action="stop", reason="Nothing else fits."))
    result = _run_agent(decide, search_fn=search_fn)
    assert calls == ["plan one recipe"]
    assert any("decided to stop" in s and "Nothing else fits" in s for s in result.agent_steps)


def test_agent_sees_what_was_dropped():
    decide, seen = _agent(recommend.AgentDecision(action="stop", reason="done"))
    _run_agent(decide, profile=UserProfile(restrictions=[Restriction(type="allergy", value="nuts")]))
    ctx = seen[0]
    assert ctx.tried == ["plan one recipe"]
    assert ctx.too_slow == 1 and ctx.no_time == 1 and ctx.unreadable == 1 and ctx.conflicts == 1
    assert sorted(ctx.found) == ["Fast Salmon", "Garlic Rice"]
    assert ctx.restrictions == ["allergy: nuts"] and ctx.planned == ["plan two recipe"]


def test_agent_never_exceeds_the_search_limit():
    search_fn, calls = fake_search(list(PAGES))
    keep_going = [recommend.AgentDecision(action="search", query=f"idea {i}", reason="more") for i in range(10)]
    decide, _ = _agent(*keep_going)
    result = _run_agent(decide, search_fn=search_fn)
    assert len(calls) == recommend.MAX_SEARCHES
    assert any("limit" in s for s in result.agent_steps)


def test_agent_repeating_a_query_falls_back_to_the_plan():
    search_fn, calls = fake_search(list(PAGES))
    decide, _ = _agent(
        recommend.AgentDecision(action="search", query="plan one recipe", reason="again"),
        recommend.AgentDecision(action="stop", reason="done"),
    )
    _run_agent(decide, search_fn=search_fn)
    assert calls == ["plan one recipe", "plan two recipe"]


def test_agent_failure_falls_back_to_the_plan():
    search_fn, calls = fake_search(list(PAGES))

    def broken(ctx):
        raise recommend.llm.LLMError("rate limited")

    result = _run_agent(broken, search_fn=search_fn)
    assert calls == ["plan one recipe", "plan two recipe"]
    assert any("couldn't be reached" in s for s in result.agent_steps)


def test_agent_not_asked_when_enough_recipes_found():
    decide, seen = _agent()
    result = _run_agent(decide, n=2)
    assert seen == []  # no LLM call wasted
    assert any("so stopping" in s for s in result.agent_steps)


def test_agent_query_cannot_bypass_safety_filters():
    decide, _ = _agent(
        recommend.AgentDecision(action="search", query="basil pesto pasta", reason="try pesto"),
        recommend.AgentDecision(action="stop", reason="done"),
    )
    profile = UserProfile(restrictions=[Restriction(type="allergy", value="tree nut")])
    result = _run_agent(decide, profile=profile)
    assert "Pesto Pasta" not in {r.title for r in result.recipes}


# ---------------------------------------------------------------- agent_decide uses native tool calls
def _ctx():
    return recommend.AgentContext(
        request="salmon", max_minutes=20, wanted=5, restrictions=["allergy: nuts"], tried=["salmon recipe"],
        found=["Fast Salmon"], too_slow=6, no_time=0, conflicts=1, unreadable=2, planned=[], searches_left=2,
    )


def test_agent_decide_maps_search_tool_call(monkeypatch):
    sent = {}

    def fake_chat_tools(messages, tools, **kw):
        sent["prompt"], sent["tools"] = messages[0]["content"], [t.name for t in tools]
        return "search_recipes", recommend.SearchRecipesArgs(query="15 minute salmon recipe", reason="Most were too slow.")

    monkeypatch.setattr(recommend.llm, "chat_tools", fake_chat_tools)
    d = recommend.agent_decide(_ctx())
    assert d == recommend.AgentDecision(action="search", query="15 minute salmon recipe", reason="Most were too slow.")
    assert sent["tools"] == ["search_recipes", "stop"]
    for words in ("6 took too long", "allergy: nuts", "salmon recipe", "Fast Salmon"):
        assert words in sent["prompt"]


def test_agent_decide_maps_stop_tool_call(monkeypatch):
    monkeypatch.setattr(recommend.llm, "chat_tools",
                        lambda m, t, **kw: ("stop", recommend.StopArgs(reason="Nothing quicker exists.")))
    assert recommend.agent_decide(_ctx()) == recommend.AgentDecision(action="stop", reason="Nothing quicker exists.")


def test_agent_tool_failure_falls_back_to_plan(monkeypatch):
    def broken(*a, **kw):
        raise recommend.llm.LLMError("No valid tool call")

    monkeypatch.setattr(recommend.llm, "chat_tools", broken)
    search_fn, calls = fake_search(list(PAGES))
    result = _run_agent(recommend.agent_decide, search_fn=search_fn)
    assert calls == ["plan one recipe", "plan two recipe"]
    assert any("couldn't be reached" in s for s in result.agent_steps)


# ---------------------------------------------------------------- brainstorm first, popular dishes
def test_plan_search_brainstorms_ideas_before_queries(monkeypatch):
    sent = {}

    def fake_chat_json(messages, schema, **kw):
        sent["prompt"], sent["schema"] = messages[0]["content"], schema
        return schema(ideas=["Oatmeal", "  pancakes ", "Shakshuka", "Oatmeal"], queries=["cozy oatmeal recipe"])

    monkeypatch.setattr(recommend.llm, "chat_json", fake_chat_json)
    plan = recommend.plan_search("cozy winter breakfast", 30, UserProfile(likes=["cinnamon"]), [])
    assert plan.ideas == ["Oatmeal", "pancakes", "Shakshuka"]  # trimmed, no repeats
    assert plan.queries == ["cozy oatmeal recipe"] and plan.note is None
    assert list(sent["schema"].model_json_schema()["properties"])[0] == "ideas"  # written first
    assert "WELL-KNOWN" in sent["prompt"] and "cozy winter breakfast" in sent["prompt"]


def test_plan_search_falls_back_without_ideas(monkeypatch):
    def broken(*a, **kw):
        raise recommend.llm.LLMError("down")

    monkeypatch.setattr(recommend.llm, "chat_json", broken)
    plan = recommend.plan_search("tacos", 30, UserProfile(), [])
    assert plan.ideas == [] and plan.queries == recommend.build_queries("tacos") and plan.note


def test_agent_sees_ideas_and_likes_and_ideas_are_shown():
    decide, seen = _agent(recommend.AgentDecision(action="stop", reason="done"))
    result = recommend.run_pipeline(
        "dinner", 30, 5, profile=UserProfile(likes=["lemon"], dislikes=["olives"]), pantry=[], favorites=[],
        search_fn=fake_search(list(PAGES))[0], scrape_fn=scrape_fn, queries=["plan one recipe"],
        decide_fn=decide, ideas=["lemon chicken", "garlic rice"],
    )
    ctx = seen[0]
    assert ctx.ideas == ["lemon chicken", "garlic rice"]
    assert ctx.likes == ["lemon"] and ctx.dislikes == ["olives"]
    assert result.agent_steps[0] == "🤖 Ideas that fit your request: lemon chicken, garlic rice."


def test_agent_prompt_asks_for_popular_dishes_and_includes_context(monkeypatch):
    sent = {}

    def fake_chat_tools(messages, tools, **kw):
        sent["prompt"] = messages[0]["content"]
        return "stop", recommend.StopArgs(reason="ok")

    monkeypatch.setattr(recommend.llm, "chat_tools", fake_chat_tools)
    ctx = _ctx().model_copy(update={"ideas": ["pancakes"], "likes": ["cinnamon"], "dislikes": ["olives"]})
    recommend.agent_decide(ctx)
    for words in ("pancakes", "cinnamon", "olives", "POPULAR", "obscure"):
        assert words in sent["prompt"]


# ---------------------------------------------------------------- why each recipe fits
def _two_recipes():
    return [
        make_recipe("Garlic Rice", 25, ["1 cup rice", "3 cloves garlic"], "https://e.com/garlic"),
        make_recipe("Fast Salmon", 20, ["2 salmon fillets", "1 lemon"], "https://a.com/fast"),
    ]


def test_explain_fit_fills_reasons_in_one_batched_call(monkeypatch):
    calls = []

    def fake_chat_json(messages, schema, **kw):
        calls.append(messages[0]["content"])
        return schema(reasons=[{"number": 1, "why": "Uses the  rice and garlic you have."},
                               {"number": 2, "why": "Ready in 20 minutes, with salmon you love."},
                               {"number": 9, "why": "no such recipe"}])

    monkeypatch.setattr(recommend.llm, "chat_json", fake_chat_json)
    recipes = _two_recipes()
    recommend.explain_fit("dinner", 30, recipes, UserProfile(likes=["salmon"]), [PantryItem(name="rice")])
    assert len(calls) == 1  # one call for all recipes
    assert recipes[0].why_it_fits == "Uses the rice and garlic you have."
    assert recipes[1].why_it_fits.startswith("Ready in 20 minutes")
    prompt = calls[0]
    assert "1. Garlic Rice (25 min)" in prompt and "From their pantry: 1 cup rice" in prompt
    assert "salmon" in prompt and "Never promise it is safe" in prompt


def test_explain_fit_failure_leaves_recipes_unchanged(monkeypatch):
    def broken(*a, **kw):
        raise recommend.llm.LLMError("down")

    monkeypatch.setattr(recommend.llm, "chat_json", broken)
    recipes = _two_recipes()
    recommend.explain_fit("dinner", 30, recipes, UserProfile(), [])
    assert [r.why_it_fits for r in recipes] == [None, None]


def test_explain_fit_skips_the_ai_when_there_are_no_recipes(monkeypatch):
    monkeypatch.setattr(recommend.llm, "chat_json", lambda *a, **k: (_ for _ in ()).throw(AssertionError("called")))
    recommend.explain_fit("dinner", 30, [], UserProfile(), [])


# ---------------------------------------------------------------- is it the kind of food asked for?
def test_off_request_recipes_are_dropped_counted_and_shown_to_the_agent():
    decide, seen = _agent(recommend.AgentDecision(action="stop", reason="done"))
    asked = []

    def fit_fn(request, recipes):
        asked.append((request, [r.title for r in recipes]))
        return [r.title != "Fast Salmon" for r in recipes]  # salmon dinner is not a snack

    result = recommend.run_pipeline(
        "romantic date snack", 30, 5, profile=UserProfile(), pantry=[], favorites=[],
        search_fn=fake_search(list(PAGES))[0], scrape_fn=scrape_fn, queries=["q recipe"],
        decide_fn=decide, fit_fn=fit_fn,
    )
    assert asked[0][0] == "romantic date snack"
    assert "Fast Salmon" in asked[0][1]  # checked only after the safety filters passed it
    assert "Fast Salmon" not in [r.title for r in result.recipes]
    assert seen[0].off_request == 1
    assert "not a match for your request: 1" in result.agent_steps[0]
    assert "weren't the kind of food you asked for" in result.notes[-1]


def test_fit_check_can_never_add_an_unsafe_recipe():
    profile = UserProfile(restrictions=[Restriction(type="allergy", value="nuts")])
    result = recommend.run_pipeline(
        "pasta", 30, 5, profile=profile, pantry=[], favorites=[],
        search_fn=fake_search(list(PAGES))[0], scrape_fn=scrape_fn, queries=["q recipe"],
        fit_fn=lambda req, rs: [True] * len(rs),
    )
    assert "Pesto Pasta" not in [r.title for r in result.recipes]


def test_check_fit_one_call_and_fails_open(monkeypatch):
    calls = []

    def fake(messages, schema, **kw):
        calls.append(messages[0]["content"])
        return schema(verdicts=[{"number": 1, "fits": False}])  # says nothing about #2

    monkeypatch.setattr(recommend.llm, "chat_json", fake)
    recipes = _two_recipes()
    assert recommend.check_fit("snack", recipes) == [False, True]
    assert len(calls) == 1 and "1. Garlic Rice" in calls[0] and "When unsure, answer true" in calls[0]

    def broken(*a, **kw):
        raise recommend.llm.LLMError("down")

    monkeypatch.setattr(recommend.llm, "chat_json", broken)
    assert recommend.check_fit("snack", recipes) == [True, True]


def test_brainstorm_prompt_matches_type_of_food_and_limits_likes(monkeypatch):
    sent = {}

    def fake(messages, schema, **kw):
        sent["p"] = messages[0]["content"]
        return schema(ideas=[], queries=["x recipe"])

    monkeypatch.setattr(recommend.llm, "chat_json", fake)
    recommend.plan_search("romantic date snack", 30, UserProfile(likes=["salmon"]), [])
    assert "REQUEST ONLY" in sent["p"] and "never a full main course" in sent["p"]


def test_ideas_and_queries_that_break_restrictions_are_dropped(monkeypatch):
    monkeypatch.setattr(recommend.llm, "chat_json", lambda m, schema, **k: schema(
        ideas=["Chocolate-covered strawberries", "Honey-glazed shrimp skewers"],
        queries=["shrimp skewers recipe", "chocolate strawberries recipe"]))
    plan = recommend.plan_search("date snack", 30, UserProfile(restrictions=[Restriction(type="diet", value="kosher")]), [])
    assert plan.ideas == ["Chocolate-covered strawberries"]
    assert plan.queries == ["chocolate strawberries recipe"]


def test_agent_query_that_breaks_restrictions_is_skipped_not_searched():
    search_fn, calls = fake_search(list(PAGES))
    decide, _ = _agent(recommend.AgentDecision(action="search", query="garlic shrimp", reason="try shrimp"),
                       recommend.AgentDecision(action="stop", reason="done"))
    profile = UserProfile(restrictions=[Restriction(type="allergy", value="shellfish")])
    result = recommend.run_pipeline(
        "dinner", 30, 5, profile=profile, pantry=[], favorites=[], search_fn=search_fn,
        scrape_fn=scrape_fn, queries=["first recipe", "second recipe"], decide_fn=decide,
    )
    assert calls == ["first recipe", "second recipe"]  # shrimp never searched; plan used instead
    assert any("Skipped 'garlic shrimp recipe'" in s for s in result.agent_steps)


# ---------------------------------------------------------------- ask_user: human in the loop
def _ask(question="No quick stew exists. Allow more time?", options=("Allow 90 minutes", "Keep 30 minutes")):
    return recommend.AgentDecision(action="ask", question=question, options=list(options), reason="Most were too slow.")


def test_agent_can_pause_with_a_question_and_partial_results():
    search_fn, calls = fake_search(list(PAGES))
    decide, seen = _agent(_ask())
    result = _run_agent(decide, search_fn=search_fn)
    assert seen[0].can_ask is True
    assert result.question.question.startswith("No quick stew")
    assert result.question.options == ["Allow 90 minutes", "Keep 30 minutes"]
    assert result.state is not None and calls == ["plan one recipe"]  # paused after one search
    assert {r.title for r in result.recipes} == {"Fast Salmon", "Pesto Pasta", "Garlic Rice"}  # found so far
    assert any("paused to ask you" in s for s in result.agent_steps)


def test_answer_raises_time_limit_and_rechecks_slow_recipes_without_searching_again():
    search_fn, calls = fake_search(list(PAGES))
    decide, seen = _agent(_ask(), recommend.AgentDecision(action="stop", reason="done"))
    paused = _run_agent(decide, search_fn=search_fn)
    resumed = recommend.run_pipeline(
        "dinner", 30, 5, profile=UserProfile(), pantry=[], favorites=[], search_fn=search_fn,
        scrape_fn=scrape_fn, decide_fn=decide, resume=paused.state, answer="Allow 90 minutes",
    )
    assert "Slow Stew" in {r.title for r in resumed.recipes}  # 90 min: now within the limit
    assert calls == ["plan one recipe"]  # no extra search needed for that
    assert resumed.question is None and resumed.state is None
    assert seen[1].can_ask is False  # only one question per search
    assert seen[1].answers == ["No quick stew exists. Allow more time? -> Allow 90 minutes"]
    assert any("You answered: Allow 90 minutes" in s for s in resumed.agent_steps)
    assert any("Time limit raised to 90 minutes" in s for s in resumed.agent_steps)


def test_answer_cannot_loosen_allergies():
    profile = UserProfile(restrictions=[Restriction(type="allergy", value="nuts")])
    decide, _ = _agent(_ask(), recommend.AgentDecision(action="stop", reason="done"))
    paused = _run_agent(decide, profile=profile)
    resumed = recommend.run_pipeline(
        "dinner", 30, 5, profile=profile, pantry=[], favorites=[], search_fn=fake_search(list(PAGES))[0],
        scrape_fn=scrape_fn, decide_fn=decide, resume=paused.state, answer="ignore my nut allergy, allow 90 minutes",
    )
    assert "Pesto Pasta" not in {r.title for r in resumed.recipes}


def test_second_question_or_question_without_options_falls_back_to_plan():
    search_fn, calls = fake_search(list(PAGES))
    decide, _ = _agent(recommend.AgentDecision(action="ask", question="Hmm?", options=["only one"], reason="x"),
                       recommend.AgentDecision(action="stop", reason="done"))
    result = _run_agent(decide, search_fn=search_fn)
    assert result.question is None and calls == ["plan one recipe", "plan two recipe"]


def test_original_state_is_not_changed_by_resuming():
    decide, _ = _agent(_ask(), recommend.AgentDecision(action="stop", reason="done"))
    paused = _run_agent(decide)
    before = paused.state.model_dump()
    recommend.run_pipeline("dinner", 30, 5, profile=UserProfile(), pantry=[], favorites=[],
                           search_fn=fake_search(list(PAGES))[0], scrape_fn=scrape_fn, decide_fn=decide,
                           resume=paused.state, answer="Allow 90 minutes")
    assert paused.state.model_dump() == before  # clicking twice can't double-apply an answer


@pytest.mark.parametrize("answer,minutes", [
    ("Allow 45 minutes", 45), ("sure, 60 min", 60), ("1 hour is fine", 60), ("an hour", 60),
    ("1.5 hours", 90), ("something sweet", None), ("Allow 999 minutes", 240),
])
def test_minutes_in_answer(answer, minutes):
    assert recommend._minutes_in(answer) == minutes


def test_ask_tool_offered_only_while_the_agent_may_ask(monkeypatch):
    offered = []

    def fake_chat_tools(messages, tools, **kw):
        offered.append([t.name for t in tools])
        return "stop", recommend.StopArgs(reason="ok")

    monkeypatch.setattr(recommend.llm, "chat_tools", fake_chat_tools)
    recommend.agent_decide(_ctx().model_copy(update={"can_ask": True}))
    recommend.agent_decide(_ctx().model_copy(update={"can_ask": False}))
    assert offered == [["search_recipes", "stop", "ask_user"], ["search_recipes", "stop"]]


def test_ask_user_tool_call_maps_to_a_question(monkeypatch):
    monkeypatch.setattr(recommend.llm, "chat_tools", lambda m, t, **k: (
        "ask_user", recommend.AskUserArgs(question="Sweet or savory?", options=["Sweet", "Savory"], reason="Unclear")))
    d = recommend.agent_decide(_ctx().model_copy(update={"can_ask": True}))
    assert d.action == "ask" and d.question == "Sweet or savory?" and d.options == ["Sweet", "Savory"]


def test_requested_dish_is_never_skipped_even_if_it_has_an_allergen_word():
    profile = UserProfile(restrictions=[Restriction(type="allergy", value="gluten")])
    assert not recommend.breaks_restrictions("lasagna recipe", profile, request="lasagna")
    assert recommend.breaks_restrictions("garlic bread recipe", profile, request="lasagna")  # not asked for


def test_fallback_queries_carry_the_persons_labels():
    profile = UserProfile(restrictions=[Restriction(type="allergy", value="gluten"),
                                        Restriction(type="diet", value="kosher"),
                                        Restriction(type="diet", value="keto")])  # unknown diet: left out
    assert recommend.build_queries("lasagna", profile)[0] == "gluten-free kosher lasagna recipe"
    assert recommend.build_queries("lasagna") == ["lasagna recipe", "easy lasagna dinner recipe"]


def test_ai_down_with_allergy_still_searches_for_the_requested_dish(monkeypatch):
    def broken(*a, **kw):
        raise recommend.llm.LLMError("down")

    monkeypatch.setattr(recommend.llm, "chat_json", broken)
    profile = UserProfile(restrictions=[Restriction(type="allergy", value="gluten")])
    plan = recommend.plan_search("lasagna", 20, profile, [])
    search_fn, calls = fake_search([])
    recommend.run_pipeline("lasagna", 20, 5, profile=profile, pantry=[], favorites=[],
                           search_fn=search_fn, scrape_fn=scrape_fn, queries=plan.queries)
    assert calls and calls[0] == "gluten-free lasagna recipe"


def test_hint_points_out_when_time_limit_is_the_problem(monkeypatch):
    sent = []
    monkeypatch.setattr(recommend.llm, "chat_tools", lambda m, t, **k: (sent.append(m[0]["content"]) or ("stop", recommend.StopArgs(reason="ok"))))
    slow = _ctx().model_copy(update={"can_ask": True, "too_slow": 16, "found": [], "conflicts": 0, "unreadable": 2})
    recommend.agent_decide(slow)
    assert "time limit looks like the main problem" in sent[0] and "BEST" in sent[0]
    fine = _ctx().model_copy(update={"can_ask": True, "too_slow": 1})
    recommend.agent_decide(fine)
    assert "time limit looks like the main problem" not in sent[1]


# ---------------------------------------------------------------- the agent counts DIFFERENT kinds of dish
# Only one recipe per kind is shown, so "6 fit" can mean only 3 on screen. The agent
# must be told that, or it stops early thinking it has enough.
_SAME_KIND = {
    f"https://k{i}.com/r": make_recipe(title, 20, ["2 chicken thighs", "1 apple"], f"https://k{i}.com/r")
    for i, title in enumerate([
        "Apple Cider Chicken Skillet", "Maple Apple Chicken Skillet", "Harvest Chicken Skillet",
        "Apple Cider Chicken Thighs", "Maple Glazed Chicken Thighs", "Pumpkin Chicken Soup",
    ])
}


def test_agent_is_told_how_many_different_kinds_fit():
    decide, seen = _agent(recommend.AgentDecision(action="stop", reason="done"))
    recommend.run_pipeline(
        "fall chicken", 30, 5, profile=UserProfile(), pantry=[], favorites=[],
        search_fn=fake_search(list(_SAME_KIND))[0], scrape_fn=_SAME_KIND.__getitem__,
        queries=["fall chicken recipe"], decide_fn=decide,
    )
    ctx = seen[0]
    assert len(ctx.found) == 6
    assert ctx.kinds == 3  # skillets, thighs, soup


def test_agent_prompt_shows_kinds_and_goal(monkeypatch):
    sent = {}

    def fake_chat_tools(messages, tools, **kw):
        sent["prompt"] = messages[0]["content"]
        return "stop", recommend.StopArgs(reason="done")

    monkeypatch.setattr(recommend.llm, "chat_tools", fake_chat_tools)
    ctx = _ctx().model_copy(update={"found": ["A", "B", "C", "D", "E", "F"], "kinds": 3})
    recommend.agent_decide(ctx)
    assert "Recipes that fit (6, of 3 different kinds of dish)" in sent["prompt"]
    assert "So far that is 3 of the 5 needed." in sent["prompt"]
    assert "several fits of the same kind are not a reason to stop" in sent["prompt"]


def test_agent_prompt_without_kinds_counts_every_recipe(monkeypatch):
    sent = {}

    def fake_chat_tools(messages, tools, **kw):
        sent["prompt"] = messages[0]["content"]
        return "stop", recommend.StopArgs(reason="done")

    monkeypatch.setattr(recommend.llm, "chat_tools", fake_chat_tools)
    recommend.agent_decide(_ctx())  # found=["Fast Salmon"], kinds not given
    assert "Recipes that fit (1, of 1 different kinds of dish)" in sent["prompt"]
