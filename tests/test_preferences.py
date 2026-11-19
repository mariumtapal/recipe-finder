"""Likes/dislikes expanded by the AI into ingredient words, then matched by plain code.
The AI is always faked here: no network, no keys."""
from core import adapt, filters, preferences, ranking, recommend
from core.models import PantryItem, UserProfile

from .helpers import make_recipe

SPICY_WORDS = ["jalapeño", "jalapeno", "cayenne", "sriracha", "red pepper flakes", "pepper", "chili flakes"]


def fake_ai(monkeypatch, reply_items):
    calls = []

    def chat_json(messages, schema, **kw):
        calls.append(messages[0]["content"])
        return schema(items=reply_items)

    monkeypatch.setattr(preferences.llm, "chat_json", chat_json)
    return calls


def test_expand_asks_once_caches_and_drops_too_generic_words(monkeypatch):
    calls = fake_ai(monkeypatch, [{"item": "Spicy food", "words": SPICY_WORDS}])
    terms = preferences.expand(["Spicy food"])
    assert "jalapeño" in terms["Spicy food"] and "cayenne" in terms["Spicy food"]
    assert "pepper" not in terms["Spicy food"]  # would flag black pepper
    assert "spicy food" in terms["Spicy food"]  # the item's own words still count
    preferences.expand(["Spicy food"])
    assert len(calls) == 1  # cached: no second AI call


def test_expand_batches_all_new_items_in_one_call(monkeypatch):
    calls = fake_ai(monkeypatch, [{"item": "sweet", "words": ["honey", "maple syrup"]},
                                  {"item": "seafood", "words": ["shrimp", "salmon"]}])
    terms = preferences.expand(["sweet", "seafood"])
    assert len(calls) == 1 and "1. sweet" in calls[0] and "2. seafood" in calls[0]
    assert "honey" in terms["sweet"] and "shrimp" in terms["seafood"]


def test_ai_failure_falls_back_to_the_items_own_words(monkeypatch):
    def broken(*a, **kw):
        raise preferences.llm.LLMError("down")

    monkeypatch.setattr(preferences.llm, "chat_json", broken)
    assert preferences.expand(["spicy food"]) == {"spicy food": ["spicy food"]}
    fake_ai(monkeypatch, [{"item": "spicy food", "words": ["cayenne"]}])
    assert "cayenne" in preferences.expand(["spicy food"])["spicy food"]  # not cached as empty: retried


def test_cached_terms_never_calls_the_ai(monkeypatch):
    monkeypatch.setattr(preferences.llm, "chat_json", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    assert preferences.cached_terms(["cilantro"]) == {"cilantro": ["cilantro"]}


# ---- the words are used by the plain-code checks
SPICY_TACOS = make_recipe("Chicken Tacos", 25, ["2 jalapenos, sliced", "8 tortillas"], "https://t.com/tacos")


def test_spicy_dislike_catches_jalapenos_with_expanded_words():
    profile = UserProfile(dislikes=["spicy food"])
    assert not filters.find_conflict_details(SPICY_TACOS, profile)  # literal match misses it
    (c,) = filters.find_conflict_details(SPICY_TACOS, profile, dislike_terms={"spicy food": ["jalapeno"]})
    assert c.kind == "dislike" and c.value == "spicy food" and c.term == "jalapeno"
    assert not c.hard  # still soft: labelled, not hidden


def test_black_pepper_is_not_spicy():
    r = make_recipe(lines=["1/2 tsp black pepper", "1 red bell pepper"])
    terms = {"spicy food": ["jalapeno", "cayenne", "chili pepper"]}
    assert not filters.find_conflict_details(r, UserProfile(dislikes=["spicy food"]), dislike_terms=terms)


def test_likes_give_a_small_ranking_boost():
    honey = make_recipe("Honey Chicken", 30, ["2 tbsp honey", "1 lb chicken"])
    plain = make_recipe("Plain Chicken", 30, ["1 lb chicken", "1 tsp salt"])
    pantry = [PantryItem(name="chicken")]
    assert ranking.score_recipe(honey, pantry, [], ["honey"]) > ranking.score_recipe(plain, pantry, [], ["honey"])
    assert ranking.score_recipe(honey, pantry, []) == ranking.score_recipe(plain, pantry, [])  # no likes: no change


def test_pipeline_labels_spicy_recipe_with_expanded_dislike():
    def search_fn(q):
        from core.search import SearchHit
        return [SearchHit(title="", url=SPICY_TACOS.url)]

    result = recommend.run_pipeline(
        "tacos", 30, 5, profile=UserProfile(dislikes=["spicy food"]), pantry=[], favorites=[],
        search_fn=search_fn, scrape_fn=lambda u: SPICY_TACOS, queries=["tacos recipe"],
        dislike_terms={"spicy food": ["jalapeno", "cayenne"]},
    )
    assert [r.title for r in result.recipes] == ["Chicken Tacos"]  # shown, not hidden
    assert result.dislikes == {SPICY_TACOS.url: ["spicy food"]}


def test_swap_panel_offers_the_jalapeno_line_using_cached_words(monkeypatch):
    fake_ai(monkeypatch, [{"item": "spicy food", "words": ["jalapeno"]}])
    preferences.expand(["spicy food"])
    lines = [c.line for c in adapt.conflicts_for(SPICY_TACOS, UserProfile(dislikes=["spicy food"]))]
    assert lines == ["2 jalapenos, sliced"]


def test_everyday_staples_are_dropped(monkeypatch):
    fake_ai(monkeypatch, [{"item": "salty", "words": ["kosher salt", "sea salt", "soy sauce", "olives", "olive oil"]}])
    words = preferences.expand(["salty"])["salty"]
    assert "soy sauce" in words and "olives" in words
    assert not {"kosher salt", "sea salt", "olive oil"} & set(words)


def test_prompt_mentions_exceptions_and_short_words(monkeypatch):
    calls = fake_ai(monkeypatch, [])
    preferences.expand(["avocado, but avocado oil is ok"])
    assert "exception" in calls[0] and '"cayenne"' in calls[0]


def test_dislike_exception_is_respected(monkeypatch):
    item = "avocado. Avocado oil is ok"
    fake_ai(monkeypatch, [{"item": item, "words": ["avocado", "guacamole"], "exceptions": ["avocado oil"]}])
    preferences.expand([item])
    profile = UserProfile(dislikes=[item])
    oil = make_recipe(lines=["2 tbsp avocado oil", "1 lb chicken"])
    toast = make_recipe(lines=["1 ripe avocado, mashed", "2 slices bread"])
    both = make_recipe(lines=["1 tbsp avocado oil and 1 avocado, diced"])
    assert not adapt.conflicts_for(oil, profile)  # the OK exception
    assert [c.line for c in adapt.conflicts_for(toast, profile)] == ["1 ripe avocado, mashed"]
    assert adapt.conflicts_for(both, profile)  # a real avocado is still on the line


def test_old_cache_format_still_loads(monkeypatch, tmp_path):
    import json
    path = tmp_path / "old.json"
    path.write_text(json.dumps({"spicy food": ["cayenne"]}))
    monkeypatch.setenv("PREFERENCE_CACHE_PATH", str(path))
    assert "cayenne" in preferences.cached_terms(["spicy food"])["spicy food"]
    assert preferences.cached_exceptions(["spicy food"]) == {"spicy food": []}



def test_reply_is_matched_by_number_even_if_the_ai_rewords_the_item(monkeypatch):
    item = "raw or cooked avocado. Avocado oil is ok"
    fake_ai(monkeypatch, [{"number": 1, "item": "Raw or cooked avocado (avocado oil OK)",
                           "words": ["avocado", "guacamole"], "exceptions": ["avocado oil"]}])
    preferences.expand([item])
    assert "guacamole" in preferences.cached_terms([item])[item]
    assert preferences.cached_exceptions([item]) == {item: ["avocado oil"]}
