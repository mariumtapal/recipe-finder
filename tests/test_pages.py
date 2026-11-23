"""Smoke tests: every page must render without exceptions, with and without data.
Uses Streamlit's headless AppTest."""
import glob
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from core import db

from .helpers import make_recipe

ROOT = Path(__file__).resolve().parents[1]
# app.py is the menu and shows home.py by default (home.py needs the menu for its
# page links, so it is tested through app.py rather than on its own).
PAGES = [str(ROOT / "app.py")] + sorted(glob.glob(str(ROOT / "pages" / "*.py")))


@pytest.mark.parametrize("page", PAGES)
def test_page_renders_empty(page):
    at = AppTest.from_file(page, default_timeout=20).run()
    assert not at.exception, at.exception


@pytest.mark.parametrize("page", PAGES)
def test_page_renders_with_data(page):
    db.add_restriction("allergy", "peanut")
    db.add_restriction("diet", "keto")
    db.add_preference("like", "salmon")
    db.add_pantry_item("garlic", 3, "clove")
    db.add_rating(make_recipe(title="Fav", url="https://x.test/fav"), 5)
    db.add_shopping_item("onions")
    at = AppTest.from_file(page, default_timeout=20).run()
    assert not at.exception, at.exception


def test_find_dinner_shows_sample_results():
    at = AppTest.from_file(str(ROOT / "pages" / "3_Find_Dinner.py"), default_timeout=20).run()
    at.text_input[0].input("fish")
    at.button[0].click()  # the form's submit button
    at.run()  # inputs inside a form only apply when submitted together
    assert not at.exception, at.exception
    assert len(at.subheader) >= 1


def test_find_dinner_adapt_flow_with_fake_ai(monkeypatch):
    """Opt in, choose 'dairy' for a kosher profile, pick a swap, get a checked card."""
    from core import adapt, recommend
    from core.filters import find_conflict_details

    db.add_restriction("diet", "kosher")
    alfredo = make_recipe(
        "Chicken Alfredo", 30, ["2 chicken breasts", "1 cup heavy cream"], "https://x.test/alfredo"
    )
    conflicts = find_conflict_details(alfredo, db.get_profile())
    fake_result = recommend.RecommendResult(
        adaptable=[recommend.AdaptableRecipe(recipe=alfredo, conflicts=conflicts)]
    )
    monkeypatch.setattr(recommend, "recommend_with_notes", lambda *a, **k: fake_result)
    monkeypatch.setattr(adapt, "suggest_swaps", lambda r, p, style: [
        adapt.SwapChoice(original="2 chicken breasts", reason="kosher (dairy meal)", options=[
            adapt.SwapOption(ingredient="2 cups mushrooms", note="sauté first"),
            adapt.SwapOption(ingredient=adapt.LEAVE_OUT),
        ])
    ])
    monkeypatch.setattr(adapt, "build_adapted", lambda r, picks, p, style: adapt.AdaptedRecipe(
        title="Chicken Alfredo (adapted)", url=r.url, ingredients=[picks["2 chicken breasts"], "1 cup heavy cream"],
        changes=["Chicken -> mushrooms"], total_minutes=25, safety_notes=["Kosher: use certified products."],
    ))

    at = AppTest.from_file(str(ROOT / "pages" / "3_Find_Dinner.py"), default_timeout=20).run()
    at.text_input[0].input("chicken")
    at.checkbox[0].check()
    at.button[0].click()
    at.run()
    assert not at.exception, at.exception
    assert any("Could work with AI changes" in s.value for s in at.subheader)

    at.radio(key="style_0").set_value("dairy").run()
    at.button(key="swapbtn_0").click().run()
    assert at.radio(key="pick_0_0").options  # swap options are shown
    at.button(key="makebtn_0").click().run()
    assert not at.exception, at.exception
    assert any("Chicken Alfredo (adapted)" in s.value for s in at.success)
    assert any("2 cups mushrooms" in m.value for m in at.markdown)


def test_adapt_section_hidden_unless_opted_in(monkeypatch):
    from core import recommend

    alfredo = make_recipe("Chicken Alfredo", 30, ["2 chicken breasts"], "https://x.test/a")
    fake = recommend.RecommendResult(adaptable=[recommend.AdaptableRecipe(recipe=alfredo, conflicts=[])])
    monkeypatch.setattr(recommend, "recommend_with_notes", lambda *a, **k: fake)
    at = AppTest.from_file(str(ROOT / "pages" / "3_Find_Dinner.py"), default_timeout=20).run()
    at.text_input[0].input("chicken")
    at.button[0].click()
    at.run()
    assert not any("Could work with AI changes" in s.value for s in at.subheader)


def test_disliked_recipe_is_shown_with_label_and_swap(monkeypatch):
    from core import adapt, recommend

    db.add_preference("dislike", "cilantro")
    r = make_recipe("Cilantro Lime Rice", 20, ["1 cup rice", "1/2 cup cilantro"], "https://x.test/rice")
    fake = recommend.RecommendResult(recipes=[r], dislikes={r.url: ["cilantro"]})
    monkeypatch.setattr(recommend, "recommend_with_notes", lambda *a, **k: fake)
    monkeypatch.setattr(adapt, "suggest_swaps", lambda recipe, p, style: [
        adapt.SwapChoice(original="1/2 cup cilantro", reason="dislike", options=[
            adapt.SwapOption(ingredient="1/2 cup parsley"), adapt.SwapOption(ingredient=adapt.LEAVE_OUT),
        ])
    ])
    monkeypatch.setattr(adapt, "build_adapted", lambda recipe, picks, p, style: adapt.AdaptedRecipe(
        title="Cilantro Lime Rice (adapted)", url=recipe.url, ingredients=["1 cup rice", picks["1/2 cup cilantro"]],
    ))

    at = AppTest.from_file(str(ROOT / "pages" / "3_Find_Dinner.py"), default_timeout=20).run()
    at.text_input[0].input("rice")
    at.button[0].click()
    at.run()
    assert any("Cilantro Lime Rice" == s.value for s in at.subheader)
    assert any("dislike" in w.value for w in at.warning)
    # The swap panel is the same _adapt_panel the adapt-flow test clicks through.
    # (AppTest can't click buttons while a star-rating widget is unset, so we only
    # check the panel is offered here.)
    assert at.button(key="swapbtn_m0").label == "Show swap options"
    assert not at.exception, at.exception


def test_find_dinner_shows_agent_steps(monkeypatch):
    from core import recommend

    fake = recommend.RecommendResult(agent_steps=["Searched 'x recipe': 1 fit.", "🤖 Agent decided to stop: done"])
    monkeypatch.setattr(recommend, "recommend_with_notes", lambda *a, **k: fake)
    at = AppTest.from_file(str(ROOT / "pages" / "3_Find_Dinner.py"), default_timeout=20).run()
    at.text_input[0].input("x")
    at.button[0].click()
    at.run()
    assert not at.exception, at.exception
    assert any("Agent decided to stop" in m.value for m in at.markdown)



def test_home_is_the_default_page_and_named_home():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
    assert not at.exception, at.exception
    assert any("Nibble Nook" in m.value and "<svg" in m.value for m in at.markdown)  # name + cookie


@pytest.mark.parametrize("page", sorted(glob.glob(str(ROOT / "pages" / "*.py"))))
def test_every_page_opens_through_the_menu(page):
    """Pages run inside app.py's st.navigation, where e.g. a second set_page_config crashes."""
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
    at.switch_page(str(Path(page).relative_to(ROOT))).run()
    assert not at.exception, at.exception


def test_agent_question_card_and_answer_resumes_search(monkeypatch):
    from core import recommend

    q = recommend.AgentQuestion(question="Allow more time?", options=["Allow 60 minutes", "Keep it quick"], reason="Too slow")
    state = recommend.SearchState(request="stew", max_minutes=30, n=5)
    paused = recommend.RecommendResult(question=q, state=state, agent_steps=["🤖 Agent paused to ask you: Allow more time?"])
    stew = make_recipe("Beef Stew", 55, ["1 lb beef"], "https://x.test/stew")
    answers = []

    def fake_resume(saved, answer):
        answers.append((saved.request, answer))
        return recommend.RecommendResult(recipes=[stew], agent_steps=[f"🙋 You answered: {answer}"])

    monkeypatch.setattr(recommend, "recommend_with_notes", lambda *a, **k: paused)
    monkeypatch.setattr(recommend, "resume_search", fake_resume)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
    at.switch_page("pages/3_Find_Dinner.py").run()
    at.text_input[0].input("stew")
    at.button[0].click().run()
    assert any("Allow more time?" in m.value for m in at.markdown)
    at.button(key="ask_opt_0").click().run()
    assert not at.exception, at.exception
    assert answers == [("stew", "Allow 60 minutes")]
    assert any("Beef Stew" == s.value for s in at.subheader)
    assert not any("Allow more time?" in m.value for m in at.markdown if "Quick question" in m.value)


def test_favorites_show_ai_notes_for_adapted_recipes():
    from core import adapt

    card = adapt.AdaptedRecipe(title="Tacos (adapted)", url="https://x.test/tacos", ingredients=["1 cup beans"],
                               changes=["Beef -> beans"])
    db.add_rating(card.as_recipe(), 5, notes=card.notes_text())
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
    at.switch_page("pages/4_Favorites.py").run()
    assert not at.exception, at.exception
    assert any("Tacos (adapted)" == s.value for s in at.subheader)
    assert any("Beef -> beans" in m.value for m in at.markdown)


def _find_page_with(monkeypatch, result, **state):
    from core import recommend

    monkeypatch.setattr(recommend, "recommend_with_notes", lambda *a, **k: result)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
    at.switch_page("pages/3_Find_Dinner.py").run()
    for k, v in state.items():
        at.session_state[k] = v
    at.text_input[0].input("cake")
    at.button[0].click().run()
    return at


def test_save_buttons_are_offered_for_adapted_and_as_is_recipes(monkeypatch):
    from core import adapt, recommend
    from core.filters import Conflict

    original = make_recipe("Oreo Cake", 30, ["2 cups flour"], "https://x.test/oreo")
    item = recommend.AdaptableRecipe(recipe=original, conflicts=[
        Conflict(kind="allergy", value="gluten", term="flour", line="2 cups flour")])
    card = adapt.AdaptedRecipe(title="Oreo Cake (adapted)", url=original.url,
                               ingredients=["2 cups gluten-free flour"], changes=["Flour -> gluten-free flour"])
    at = _find_page_with(monkeypatch, recommend.RecommendResult(adaptable=[item]), show_adaptable=True)
    at.session_state["show_adaptable"] = True
    at.session_state["card_0"] = card
    at.run()
    assert not at.exception, at.exception
    # AppTest can't click buttons while a star-rating widget is unset, so check the
    # buttons are offered here; saving itself is tested in test_db.py.
    assert at.button(key="save_asis_0").label == "💾 Save as is (no changes)"
    assert at.button(key="save_adapted_0").label == "💾 Save this version to Favorites"


def test_favorites_lists_saved_unrated_recipes():
    db.save_recipe_to_favorites(make_recipe("Brownies", 30, ["1 egg"], "https://x.test/b"))
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
    at.switch_page("pages/4_Favorites.py").run()
    assert not at.exception, at.exception
    assert any("Brownies" == s.value for s in at.subheader)
    assert any("Saved, not rated yet" in c.value for c in at.caption)


def test_you_have_shows_pantry_items_not_recipe_amounts(monkeypatch):
    from core import recommend

    db.add_pantry_item("flour", None, None)
    db.add_pantry_item("eggs", 12, None)
    r = make_recipe("Pancakes", 20, ["2 cups all-purpose flour", "3 large eggs", "1 cup milk"], "https://x.test/pancakes")
    monkeypatch.setattr(recommend, "recommend_with_notes", lambda *a, **k: recommend.RecommendResult(recipes=[r]))

    at = AppTest.from_file(str(ROOT / "pages" / "3_Find_Dinner.py"), default_timeout=20).run()
    at.text_input[0].input("pancakes")
    at.button[0].click()
    at.run()
    have = [m.value for m in at.markdown if m.value.startswith("**You have:**")]
    assert have == ["**You have:** flour, eggs (12)"]  # no "2 cups", no "3 large"
    assert not at.exception, at.exception
