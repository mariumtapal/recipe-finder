"""AI adaptation with a fake LLM: the code must catch anything unsafe the AI suggests."""
import pytest

from core import adapt
from core.models import Restriction, UserProfile

from .helpers import make_recipe


def prof(*restrictions):
    return UserProfile(restrictions=[Restriction(type=t, value=v) for t, v in restrictions])


CHICKEN_ALFREDO = make_recipe(
    "Chicken Alfredo", 30, ["2 chicken breasts", "1 cup heavy cream", "1/2 cup parmesan", "200 g fettuccine"]
)


def fake_llm(monkeypatch, reply_by_schema):
    """Make llm.chat_json return a fixed reply for each schema; record prompts."""
    prompts = []

    def chat_json(messages, schema, **kw):
        prompts.append(messages[0]["content"])
        return schema.model_validate(reply_by_schema[schema.__name__])

    monkeypatch.setattr(adapt.llm, "chat_json", chat_json)
    return prompts


# ---------------------------------------------------------------- kosher style
def test_kosher_asks_meat_or_dairy_when_recipe_has_either():
    assert adapt.needs_kosher_style(CHICKEN_ALFREDO, prof(("diet", "kosher")))
    assert not adapt.needs_kosher_style(make_recipe(lines=["1 cup rice"]), prof(("diet", "kosher")))
    assert not adapt.needs_kosher_style(CHICKEN_ALFREDO, prof(("diet", "vegetarian")))


def test_kosher_dairy_meal_must_change_the_chicken_only():
    lines = [c.line for c in adapt.conflicts_for(CHICKEN_ALFREDO, prof(("diet", "kosher")), "dairy")]
    assert lines == ["2 chicken breasts"]


def test_kosher_meat_meal_must_change_the_dairy():
    lines = [c.line for c in adapt.conflicts_for(CHICKEN_ALFREDO, prof(("diet", "kosher")), "meat")]
    assert lines == ["1 cup heavy cream", "1/2 cup parmesan"]


# ---------------------------------------------------------------- swap options
def test_unsafe_options_from_ai_are_dropped_and_leave_out_added(monkeypatch):
    fake_llm(monkeypatch, {"_SwapReply": {"swaps": [
        {"line_number": 1, "options": [
            {"ingredient": "1 can chickpeas, drained", "note": "add at the end"},
            {"ingredient": "200 g turkey breast", "note": "AI mistake: still meat"},
            {"ingredient": "200 g firm tofu, cubed", "note": "press first"},
        ]},
    ]}})
    (choice,) = adapt.suggest_swaps(CHICKEN_ALFREDO, prof(("diet", "kosher")), "dairy")
    assert choice.original == "2 chicken breasts"
    assert [o.ingredient for o in choice.options] == [
        "1 can chickpeas, drained", "200 g firm tofu, cubed", adapt.LEAVE_OUT,
    ]


def test_allergy_option_with_allergen_is_dropped(monkeypatch):
    r = make_recipe("Pesto Pasta", 15, ["200 g pasta", "1/4 cup basil pesto"])
    fake_llm(monkeypatch, {"_SwapReply": {"swaps": [
        {"line_number": 1, "options": [
            {"ingredient": "1/4 cup walnut pesto"},           # still nuts: must be dropped
            {"ingredient": "1/4 cup nut-free pesto"},         # labelled safe
            {"ingredient": "1/4 cup sunflower seed pesto"},   # "pesto" = hidden nuts unless labelled nut-free
            {"ingredient": "2 tbsp toasted sunflower seeds"},  # no nut word
        ]},
    ]}})
    (choice,) = adapt.suggest_swaps(r, prof(("allergy", "nuts")))
    assert [o.ingredient for o in choice.options] == [
        "1/4 cup nut-free pesto", "2 tbsp toasted sunflower seeds", adapt.LEAVE_OUT,
    ]


def test_missing_ai_answer_for_a_line_still_offers_leave_out(monkeypatch):
    fake_llm(monkeypatch, {"_SwapReply": {"swaps": []}})
    choices = adapt.suggest_swaps(CHICKEN_ALFREDO, prof(("diet", "kosher")), "meat")
    assert [c.original for c in choices] == ["1 cup heavy cream", "1/2 cup parmesan"]
    assert all([o.ingredient for o in c.options] == [adapt.LEAVE_OUT] for c in choices)


def test_swap_prompt_includes_needs_and_lines(monkeypatch):
    prompts = fake_llm(monkeypatch, {"_SwapReply": {"swaps": []}})
    adapt.suggest_swaps(CHICKEN_ALFREDO, prof(("diet", "kosher")), "dairy")
    assert "kosher dairy meal" in prompts[0] and "1: 2 chicken breasts" in prompts[0]


def test_nothing_to_swap_makes_no_llm_call(monkeypatch):
    prompts = fake_llm(monkeypatch, {})
    assert adapt.suggest_swaps(make_recipe(lines=["1 cup rice"]), prof(("diet", "vegan"))) == []
    assert prompts == []


# ---------------------------------------------------------------- adapted card
def test_adapted_card_passes_recheck(monkeypatch):
    fake_llm(monkeypatch, {"_AdaptReply": {
        "ingredients": ["1 can chickpeas, drained", "1 cup heavy cream", "1/2 cup parmesan", "200 g fettuccine"],
        "changes": ["Chicken -> chickpeas"],
        "cooking_notes": ["Warm the chickpeas in the sauce for 3 minutes"],
        "total_minutes": 20,
    }})
    card = adapt.build_adapted(
        CHICKEN_ALFREDO, {"2 chicken breasts": "1 can chickpeas, drained"}, prof(("diet", "kosher")), "dairy"
    )
    assert not card.blocked
    assert card.total_minutes == 20
    assert any("Kosher" in n and "dairy meal" in n for n in card.safety_notes)


def test_ai_that_sneaks_the_meat_back_is_blocked(monkeypatch):
    fake_llm(monkeypatch, {"_AdaptReply": {
        "ingredients": ["2 chicken breasts", "1 cup heavy cream"], "changes": [], "cooking_notes": [],
    }})
    card = adapt.build_adapted(CHICKEN_ALFREDO, {"2 chicken breasts": adapt.LEAVE_OUT}, prof(("diet", "kosher")), "dairy")
    assert card.blocked
    assert "chicken" in card.still_conflicts[0]


def test_vegetarian_swap_card(monkeypatch):
    r = make_recipe("Bacon Pasta", 25, ["4 slices bacon", "200 g spaghetti", "1 cup chicken stock"])
    fake_llm(monkeypatch, {"_AdaptReply": {
        "ingredients": ["150 g smoked tofu, diced", "200 g spaghetti", "1 cup vegetable stock"],
        "changes": ["Bacon -> smoked tofu", "Chicken stock -> vegetable stock"],
        "cooking_notes": ["Fry the tofu 2 minutes longer until crisp"],
        "total_minutes": 27,
    }})
    card = adapt.build_adapted(
        r, {"4 slices bacon": "150 g smoked tofu, diced", "1 cup chicken stock": "1 cup vegetable stock"},
        prof(("diet", "vegetarian")),
    )
    assert not card.blocked and card.changes and card.cooking_notes


def test_allergy_adaptation_always_carries_a_warning(monkeypatch):
    r = make_recipe("Pesto Pasta", 15, ["200 g pasta", "1/4 cup basil pesto"])
    fake_llm(monkeypatch, {"_AdaptReply": {"ingredients": ["200 g pasta", "1/4 cup nut-free pesto"]}})
    card = adapt.build_adapted(r, {"1/4 cup basil pesto": "1/4 cup nut-free pesto"}, prof(("allergy", "nuts")))
    assert not card.blocked
    assert any("allergen" in n for n in card.safety_notes)


def test_llm_error_propagates_for_ui_to_handle(monkeypatch):
    def broken(*a, **kw):
        raise adapt.llm.LLMError("rate limited")

    monkeypatch.setattr(adapt.llm, "chat_json", broken)
    with pytest.raises(adapt.llm.LLMError):
        adapt.suggest_swaps(CHICKEN_ALFREDO, prof(("diet", "vegetarian")))


def test_dislike_swap_offers_options_and_leftover_dislike_only_warns(monkeypatch):
    r = make_recipe("Cilantro Lime Rice", 20, ["1 cup rice", "1/2 cup cilantro", "1 lime"])
    p = UserProfile(dislikes=["cilantro"])
    fake_llm(monkeypatch, {
        "_SwapReply": {"swaps": [{"line_number": 1, "options": [{"ingredient": "1/2 cup parsley"}]}]},
        "_AdaptReply": {"ingredients": ["1 cup rice", "1/4 cup cilantro", "1 lime"]},
    })
    (choice,) = adapt.suggest_swaps(r, p)  # title mention is NOT offered as a swap
    assert choice.original == "1/2 cup cilantro"
    assert [o.ingredient for o in choice.options] == ["1/2 cup parsley", adapt.LEAVE_OUT]
    card = adapt.build_adapted(r, {"1/2 cup cilantro": "1/2 cup parsley"}, p)
    assert not card.blocked  # dislikes never block
    assert any("dislike" in n for n in card.safety_notes)


# ---------------------------------------------------------------- rate and save an adapted recipe
def _card(ingredients=("1 can chickpeas", "1 cup cream")):
    return adapt.AdaptedRecipe(
        title="Chicken Alfredo (adapted)", url="https://www.example.com/alfredo", ingredients=list(ingredients),
        changes=["Chicken -> chickpeas"], cooking_notes=["Warm the chickpeas 3 minutes"], total_minutes=20,
    )


def test_adapted_recipe_is_its_own_recipe_with_a_stable_url():
    r = _card().as_recipe()
    assert r.url.startswith("https://www.example.com/alfredo#nibble-adapted-")
    assert r.url == _card().as_recipe().url  # same swaps -> same saved recipe
    assert r.url != _card(("1 cup mushrooms", "1 cup cream")).as_recipe().url  # different swaps -> separate
    assert [i.raw for i in r.ingredients] == ["1 can chickpeas", "1 cup cream"]
    assert r.source_site == "example.com" and r.total_minutes == 20


def test_rating_an_adapted_recipe_saves_it_with_notes_without_touching_the_original():
    from core import db
    original = make_recipe("Chicken Alfredo", 30, ["2 chicken breasts", "1 cup cream"], "https://www.example.com/alfredo")
    db.add_rating(original, 3)
    card = _card()
    db.add_rating(card.as_recipe(), 5, notes=card.notes_text())
    favs = db.list_favorites()
    assert [f.title for f in favs] == ["Chicken Alfredo (adapted)"]
    assert "What changed: Chicken -> chickpeas" in favs[0].notes and "Cooking notes:" in favs[0].notes
    rated = {f.title: f.rating for f in db.list_rated_recipes()}
    assert rated == {"Chicken Alfredo": 3, "Chicken Alfredo (adapted)": 5}
