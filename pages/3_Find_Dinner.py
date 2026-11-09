import streamlit as st

from core import db, ranking, recommend
from core.models import FAVORITE_THRESHOLD

st.set_page_config(page_title="Find dinner", page_icon="🍳")
db.init_db()
st.title("🍳 Find dinner")

st.session_state.setdefault("results", [])
st.session_state.setdefault("notes", [])  # pipeline messages, e.g. why fewer than 5
st.session_state.setdefault("saved_ratings", {})  # recipe url -> rating already stored

with st.form("search"):
    request = st.text_input("What are you in the mood for?", placeholder="fish, pasta, something with chicken...")
    max_minutes = st.slider("Maximum cooking time (minutes)", 10, 120, 30, step=5)
    submitted = st.form_submit_button("Find recipes")

if submitted and request.strip():
    with st.spinner("Searching the web and reading recipe pages (this can take up to a minute)..."):
        try:
            result = recommend.recommend_with_notes(request.strip(), max_minutes)
            st.session_state["results"] = result.recipes
            st.session_state["notes"] = result.notes
            st.session_state["saved_ratings"] = {}
        except Exception as e:  # don't crash the whole page on an API hiccup
            st.session_state["results"] = []
            st.session_state["notes"] = []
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
