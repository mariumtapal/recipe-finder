import random

import streamlit as st

import ui
from core import adapt, db, ranking, recommend
from core.models import Recipe

db.init_db()

# Shown while a search runs (one picked at random each time).
LOADING_LINES = [
    "🍪 Nibbling through the internet's recipe box for you…",
    "🥄 Stirring up some tasty ideas…",
    "🧁 Peeking into kitchens around the world…",
    "🍳 Whisking together recipes just for you…",
    "🫖 Brewing up something cozy…",
]

ui.page_header("🧑‍🍳", "What are you in the mood to eat?", "Tell me what you are craving and how much time you have.", "peach")

st.session_state.setdefault("results", [])
st.session_state.setdefault("notes", [])  # pipeline messages, e.g. why fewer than 5
st.session_state.setdefault("saved_ratings", {})  # recipe url -> rating already stored
st.session_state.setdefault("adaptable", [])  # recipes AI could adapt (shown only if opted in)
st.session_state.setdefault("show_adaptable", False)
st.session_state.setdefault("dislikes", {})  # recipe url -> disliked items it contains
st.session_state.setdefault("reminders", {})  # recipe url -> e.g. "use the gluten-free option"
st.session_state.setdefault("agent_steps", [])  # what the search agent did, step by step
st.session_state.setdefault("question", None)  # the agent's question to the user, if it asked one
st.session_state.setdefault("search_state", None)  # saved search, resumed after the user answers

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


def _show_result(result: recommend.RecommendResult) -> None:
    """Store a (possibly paused) search result so it survives Streamlit reruns."""
    st.session_state["results"] = result.recipes
    st.session_state["notes"] = result.notes
    st.session_state["adaptable"] = result.adaptable
    st.session_state["dislikes"] = result.dislikes
    st.session_state["reminders"] = result.reminders
    st.session_state["agent_steps"] = result.agent_steps
    st.session_state["question"] = result.question
    st.session_state["search_state"] = result.state


def _clear_result() -> None:
    _show_result(recommend.RecommendResult())


# Fixed slots: these two containers exist on EVERY run, so a rerun draws the spinner and
# the question card in the same place as before instead of shifting them (which made
# the old card linger below the new one, faded, while the next search ran).
status_slot = st.container()
question_slot = st.container()

if submitted and request.strip():
    _clear_adapt_state()
    with status_slot, st.spinner(random.choice(LOADING_LINES)):
        try:
            _show_result(recommend.recommend_with_notes(request.strip(), max_minutes))
            st.session_state["show_adaptable"] = allow_adapt
            st.session_state["saved_ratings"] = {}
        except Exception as e:  # don't crash the whole page on an API hiccup
            _clear_result()
            st.error(f"Something went wrong while searching: {e}")


def _queue_answer(text: str | None = None) -> None:
    """Button/form callback: remember the answer; it is sent on the run that follows."""
    text = text if text is not None else st.session_state.get("ask_other_text", "")
    if text and text.strip():
        st.session_state["pending_answer"] = text.strip()


# Human in the loop: send the user's answer back and let the agent continue.
if (answer := st.session_state.pop("pending_answer", None)) and st.session_state["search_state"] is not None:
    st.session_state["question"] = None  # the old card disappears right away
    with status_slot, st.spinner(random.choice(LOADING_LINES)):
        try:
            _show_result(recommend.resume_search(st.session_state["search_state"], answer))
        except Exception as e:
            st.session_state["search_state"] = None
            st.error(f"Something went wrong while continuing the search: {e}")

# ------------------------------------------------------------ the agent's question (ask_user tool)
if (question := st.session_state["question"]) is not None:
    with question_slot.container(border=True):
        st.markdown(f"#### 🙋 Quick question\n{question.question}")
        if question.reason:
            st.caption(question.reason)
        cols = st.columns(len(question.options))
        for i, (col, option) in enumerate(zip(cols, question.options)):
            col.button(option, key=f"ask_opt_{i}", on_click=_queue_answer, args=(option,))
        with st.form("ask_other", clear_on_submit=True, border=False):
            st.text_input("Or type your own answer", placeholder="e.g. something sweet, under an hour",
                          key="ask_other_text")
            st.form_submit_button("Send answer", on_click=_queue_answer)
        st.caption("Below is what I've found so far.")

pantry = db.list_pantry()
profile = db.get_profile()


# ------------------------------------------------------------ AI adaptation helpers
def _option_label(option: adapt.SwapOption) -> str:
    return f"{option.ingredient} — {option.note}" if option.note else option.ingredient


def _save_button(recipe: Recipe, key: str, notes: str | None = None, label: str = "💾 Save to Favorites") -> None:
    """Save a recipe to Favorites without rating it (it can be rated later)."""
    saved = st.session_state.setdefault("saved_urls", set())
    if recipe.url in saved:
        st.caption("✅ Saved to Favorites")
    elif st.button(label, key=f"save_{key}"):
        db.save_recipe_to_favorites(recipe, notes)
        saved.add(recipe.url)
        st.toast(f"Saved '{recipe.title}' to Favorites 💾")
        st.rerun()


def _show_card(card: adapt.AdaptedRecipe, key: str) -> None:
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
    adapted = card.as_recipe()  # its own recipe, so it can be rated and saved
    c1, c2 = st.columns(2)
    with c1:
        _save_button(adapted, f"adapted_{key}", notes=card.notes_text() or None,
                     label="💾 Save this version to Favorites")
        st.caption("Or rate it (saves it too):")
        stars = st.feedback("stars", key=f"adapt_stars_{key}")
        if stars is not None:
            rating = stars + 1
            if st.session_state["saved_ratings"].get(adapted.url) != rating:
                db.add_rating(adapted, rating, notes=card.notes_text() or None)
                st.session_state["saved_ratings"][adapted.url] = rating
                st.toast(f"Saved '{adapted.title}' to Favorites ({'⭐' * rating})")
    with c2:
        _, need = ranking.split_by_pantry(adapted, pantry)
        if need and st.button("Add missing to shopping list", key=f"adapt_shop_{key}"):
            for ing in need:
                db.add_shopping_item(ing.raw, None, None, card.url)
            st.toast(f"Added {len(need)} items")


def _adapt_panel(recipe: Recipe, key: str, ask_kosher_style: bool = True) -> None:
    """Swap options -> user picks -> adapted card. Used for recipes that don't fit
    and for recipes that contain something the user dislikes."""
    style = None
    if ask_kosher_style and adapt.needs_kosher_style(recipe, profile):
        style = st.radio(
            "Kosher: should this be a meat or a dairy meal?",
            ["meat", "dairy"], index=None, horizontal=True, key=f"style_{key}",
        )
    ready = style is not None or not (ask_kosher_style and adapt.needs_kosher_style(recipe, profile))

    if st.button("Show swap options", key=f"swapbtn_{key}", disabled=not ready):
        with st.spinner("Asking the AI for swaps..."):
            try:
                st.session_state[f"swaps_{key}"] = (style, adapt.suggest_swaps(recipe, profile, style))
                st.session_state.pop(f"card_{key}", None)
            except Exception:
                st.error("The AI couldn't suggest swaps right now (it may be busy). Try again in a minute.")

    saved = st.session_state.get(f"swaps_{key}")
    if saved and saved[0] == style:
        choices = saved[1]
        if not choices:
            st.info("Nothing in the ingredient list needs to change.")
        picks: dict[str, str] = {}
        for n, choice in enumerate(choices):
            option = st.radio(
                f"Replace **{choice.original}**",
                choice.options, format_func=_option_label, key=f"pick_{key}_{n}",
            )
            st.caption(f"Why: {choice.reason}")
            picks[choice.original] = option.ingredient
        if choices and st.button("Make adapted version", key=f"makebtn_{key}", type="primary"):
            with st.spinner("Adjusting amounts and cooking notes..."):
                try:
                    st.session_state[f"card_{key}"] = adapt.build_adapted(recipe, picks, profile, style)
                except Exception:
                    st.error("The AI couldn't adapt this recipe right now. Try again in a minute.")

    if card := st.session_state.get(f"card_{key}"):
        _show_card(card, key)


# ------------------------------------------------------------ results
for note in st.session_state["notes"]:
    st.info(note)

if st.session_state["agent_steps"]:
    with st.expander("🤖 How the agent searched"):
        for n, step in enumerate(st.session_state["agent_steps"], 1):
            st.markdown(f"{n}. {step}")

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
                st.markdown(f"💡 *{recipe.why_it_fits}*")
            disliked = st.session_state["dislikes"].get(recipe.url)
            if disliked:
                st.warning("Contains something you dislike: " + ", ".join(disliked))
            for reminder in st.session_state["reminders"].get(recipe.url, []):
                st.warning("Remember to " + reminder.split(": ", 1)[1])
            if have:
                used = ranking.pantry_items_used(recipe, pantry)
                st.markdown("**You have:** " + ", ".join(ranking.pantry_label(p) for p in used))
            if need:
                st.markdown("**You need:** " + ", ".join(ing.name or ing.raw for ing in need))
            st.link_button("Open recipe", recipe.url)

            c1, c2 = st.columns(2)
            with c1:
                st.caption("Rate it:")
                stars = st.feedback("stars", key=f"stars_{i}")
                if stars is not None:
                    rating = stars + 1
                    if st.session_state["saved_ratings"].get(recipe.url) != rating:
                        db.add_rating(recipe, rating)
                        st.session_state["saved_ratings"][recipe.url] = rating
                        st.toast(f"Saved '{recipe.title}' to Favorites ({'⭐' * rating})")
            with c2:
                _save_button(recipe, f"main_{i}")
                if need and st.button("Add missing to shopping list", key=f"shop_{i}"):
                    for ing in need:
                        db.add_shopping_item(ing.name or ing.raw, ing.quantity, ing.unit, recipe.url)
                    st.toast(f"Added {len(need)} items")
        # Only offer swaps when a disliked item is in the ingredient list (not just the title).
        if disliked and any(c.kind == "dislike" for c in adapt.conflicts_for(recipe, profile)):
            with st.expander("Swap what you dislike with AI"):
                # The recipe already fits diets/allergies; swaps are re-checked anyway.
                _adapt_panel(recipe, key=f"m{i}", ask_kosher_style=False)


# ------------------------------------------------------------ AI adaptation (opt-in)
if st.session_state["show_adaptable"] and st.session_state["adaptable"]:
    st.divider()
    st.subheader("🤖 Could work with AI changes")
    st.caption("These don't fit as written. AI can suggest swaps; the app re-checks every result against your profile.")

    for j, item in enumerate(st.session_state["adaptable"]):
        recipe = item.recipe
        with st.container(border=True):
            st.markdown(f"**{recipe.title}**  \n⏱ {recipe.total_minutes} min · {recipe.source_site or ''}")
            st.caption("Doesn't fit because: " + "; ".join(dict.fromkeys(c.message for c in item.conflicts)))
            st.link_button("Open original recipe", recipe.url)
            _save_button(
                recipe, f"asis_{j}", label="💾 Save as is (no changes)",
                notes="Saved as is. Doesn't fit your profile as written: "
                + "; ".join(dict.fromkeys(c.message for c in item.conflicts)),
            )
            with st.expander("Adapt with AI"):
                _adapt_panel(recipe, key=str(j))
elif st.session_state["show_adaptable"] and submitted:
    st.caption("No recipes were close enough to adapt for this search.")
