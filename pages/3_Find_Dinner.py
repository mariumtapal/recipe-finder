import streamlit as st

from core import adapt, db, ranking, recommend
from core.models import FAVORITE_THRESHOLD, Ingredient, Recipe

st.set_page_config(page_title="Find dinner", page_icon="🍳")
db.init_db()
st.title("🍳 Find dinner")

st.session_state.setdefault("results", [])
st.session_state.setdefault("notes", [])  # pipeline messages, e.g. why fewer than 5
st.session_state.setdefault("saved_ratings", {})  # recipe url -> rating already stored
st.session_state.setdefault("adaptable", [])  # recipes AI could adapt (shown only if opted in)
st.session_state.setdefault("show_adaptable", False)

with st.form("search"):
    request = st.text_input("What are you in the mood for?", placeholder="fish, pasta, something with chicken...")
    max_minutes = st.slider("Maximum cooking time (minutes)", 10, 120, 30, step=5)
    allow_adapt = st.checkbox(
        "Also show recipes that AI could adapt to fit my diet or allergies",
        help="E.g. make a chicken recipe vegetarian, or a meat-and-dairy recipe kosher.",
    )
    submitted = st.form_submit_button("Find recipes")


def _clear_adapt_state() -> None:
    """A new search invalidates any swap options or adapted cards on screen."""
    for key in list(st.session_state):
        if key.startswith(("swaps_", "card_", "pick_", "style_")):
            del st.session_state[key]


if submitted and request.strip():
    _clear_adapt_state()
    with st.spinner("Searching the web and reading recipe pages (this can take up to a minute)..."):
        try:
            result = recommend.recommend_with_notes(request.strip(), max_minutes)
            st.session_state["results"] = result.recipes
            st.session_state["notes"] = result.notes
            st.session_state["adaptable"] = result.adaptable
            st.session_state["show_adaptable"] = allow_adapt
            st.session_state["saved_ratings"] = {}
        except Exception as e:  # don't crash the whole page on an API hiccup
            st.session_state["results"] = []
            st.session_state["notes"] = []
            st.session_state["adaptable"] = []
            st.error(f"Something went wrong while searching: {e}")

for note in st.session_state["notes"]:
    st.info(note)

pantry = db.list_pantry()
for i, recipe in enumerate(st.session_state["results"]):
    have, need = ranking.split_by_pantry(recipe, pantry)
    with st.container(border=True):
        left, right = st.columns([1, 3])
        with left:
            if recipe.image_url:
                st.image(recipe.image_url)
        with right:
            st.subheader(recipe.title)
            meta = [f"⏱ {recipe.total_minutes} min"] if recipe.total_minutes else []
            if recipe.source_site:
                meta.append(recipe.source_site)
            st.caption(" · ".join(meta))
            if recipe.why_it_fits:
                st.write(recipe.why_it_fits)
            if have:
                st.markdown("**You have:** " + ", ".join(ing.name or ing.raw for ing in have))
            if need:
                st.markdown("**You need:** " + ", ".join(ing.name or ing.raw for ing in need))
            st.link_button("Open recipe", recipe.url)

            c1, c2 = st.columns(2)
            with c1:
                st.caption("Rate it after cooking:")
                stars = st.feedback("stars", key=f"stars_{i}")
                if stars is not None:
                    rating = stars + 1
                    if st.session_state["saved_ratings"].get(recipe.url) != rating:
                        db.add_rating(recipe, rating)
                        st.session_state["saved_ratings"][recipe.url] = rating
                        if rating >= FAVORITE_THRESHOLD:
                            st.toast(f"Saved '{recipe.title}' to Favorites ⭐")
            with c2:
                if need and st.button("Add missing to shopping list", key=f"shop_{i}"):
                    for ing in need:
                        db.add_shopping_item(ing.name or ing.raw, ing.quantity, ing.unit, recipe.url)
                    st.toast(f"Added {len(need)} items")


# ------------------------------------------------------------ AI adaptation (opt-in)
def _option_label(option: adapt.SwapOption) -> str:
    return f"{option.ingredient} — {option.note}" if option.note else option.ingredient


def _show_card(card: adapt.AdaptedRecipe, j: int) -> None:
    if card.blocked:
        st.error("The AI's version still doesn't fit, so it's blocked:\n\n- " + "\n- ".join(card.still_conflicts))
        return
    st.success(f"**{card.title}**" + (f" · ⏱ about {card.total_minutes} min" if card.total_minutes else ""))
    st.markdown("**Ingredients**\n" + "\n".join(f"- {line}" for line in card.ingredients))
    if card.changes:
        st.markdown("**What changed**\n" + "\n".join(f"- {c}" for c in card.changes))
    if card.cooking_notes:
        st.markdown("**Cooking notes**\n" + "\n".join(f"- {c}" for c in card.cooking_notes))
    for note in card.safety_notes:
        if note.startswith("⚠️"):
            st.warning(note)
        else:
            st.caption(note)
    st.link_button("Open original recipe (follow its steps with these swaps)", card.url)
    adapted = Recipe(url=card.url, title=card.title, ingredients=[Ingredient(raw=x) for x in card.ingredients])
    _, need = ranking.split_by_pantry(adapted, pantry)
    if need and st.button("Add missing to shopping list", key=f"adapt_shop_{j}"):
        for ing in need:
            db.add_shopping_item(ing.raw, None, None, card.url)
        st.toast(f"Added {len(need)} items")


if st.session_state["show_adaptable"] and st.session_state["adaptable"]:
    st.divider()
    st.subheader("🤖 Could work with AI changes")
    st.caption("These don't fit as written. AI can suggest swaps; the app re-checks every result against your profile.")
    profile = db.get_profile()

    for j, item in enumerate(st.session_state["adaptable"]):
        recipe = item.recipe
        with st.container(border=True):
            st.markdown(f"**{recipe.title}**  \n⏱ {recipe.total_minutes} min · {recipe.source_site or ''}")
            st.caption("Doesn't fit because: " + "; ".join(dict.fromkeys(c.message for c in item.conflicts)))
            st.link_button("Open original recipe", recipe.url)

            with st.expander("Adapt with AI"):
                style = None
                if adapt.needs_kosher_style(recipe, profile):
                    style = st.radio(
                        "Kosher: should this be a meat or a dairy meal?",
                        ["meat", "dairy"], index=None, horizontal=True, key=f"style_{j}",
                    )
                ready = style is not None or not adapt.needs_kosher_style(recipe, profile)

                if st.button("Show swap options", key=f"swapbtn_{j}", disabled=not ready):
                    with st.spinner("Asking the AI for swaps..."):
                        try:
                            st.session_state[f"swaps_{j}"] = (style, adapt.suggest_swaps(recipe, profile, style))
                            st.session_state.pop(f"card_{j}", None)
                        except Exception:
                            st.error("The AI couldn't suggest swaps right now (it may be busy). Try again in a minute.")

                saved = st.session_state.get(f"swaps_{j}")
                if saved and saved[0] == style:
                    choices = saved[1]
                    if not choices:
                        st.info("With that choice, nothing needs to change. This recipe already fits.")
                    picks: dict[str, str] = {}
                    for k, choice in enumerate(choices):
                        option = st.radio(
                            f"Replace **{choice.original}**",
                            choice.options, format_func=_option_label, key=f"pick_{j}_{k}",
                        )
                        st.caption(f"Why: {choice.reason}")
                        picks[choice.original] = option.ingredient
                    if choices and st.button("Make adapted version", key=f"makebtn_{j}", type="primary"):
                        with st.spinner("Adjusting amounts and cooking notes..."):
                            try:
                                st.session_state[f"card_{j}"] = adapt.build_adapted(recipe, picks, profile, style)
                            except Exception:
                                st.error("The AI couldn't adapt this recipe right now. Try again in a minute.")

                if card := st.session_state.get(f"card_{j}"):
                    _show_card(card, j)
elif st.session_state["show_adaptable"] and submitted:
    st.caption("No recipes were close enough to adapt for this search.")
