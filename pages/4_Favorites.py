import streamlit as st

from core import db
from core.categorize import CATEGORIES, auto_category

import ui

db.init_db()
ui.page_header("⭐", "Favorites", "Every recipe you've rated.", "butter")

favorites = db.list_rated_recipes()
if not favorites:
    st.info("Nothing here yet. Rate a recipe on the Find Recipe page.")

overrides = db.get_category_overrides()


def category_of(fav) -> str:
    return overrides.get(fav.url) or auto_category(fav)


shown = sorted({category_of(f) for f in favorites})
picked = st.multiselect("Show categories", shown, placeholder="All categories")
if picked:
    favorites = [f for f in favorites if category_of(f) in picked]

sort_by = st.radio(
    "Sort by", ["Newest", "Highest rated", "Lowest rated"], horizontal=True, key="fav_sort"
)
if sort_by == "Highest rated":
    favorites = sorted(favorites, key=lambda f: -f.rating)  # stable: newest first within a rating
elif sort_by == "Lowest rated":
    favorites = sorted(favorites, key=lambda f: f.rating)

# TODO(lane B): search/filter, re-rate, remove, "cook this again" button
for fav in favorites:
    with st.container(border=True):
        st.subheader(fav.title)
        bits = [f"{'⭐' * fav.rating} ({fav.rating}/5)"]
        if fav.total_minutes:
            bits.append(f"⏱ {fav.total_minutes} min")
        if fav.source_site:
            bits.append(fav.source_site)
        st.caption(" · ".join(bits))
        cat = category_of(fav)
        new_cat = st.selectbox(
            "Category", CATEGORIES, index=CATEGORIES.index(cat) if cat in CATEGORIES else 0,
            key=f"cat_{fav.url}",
        )
        if new_cat != cat:
            db.set_category(fav.url, new_cat)
            st.rerun()
        if fav.notes:  # e.g. an AI-adapted recipe's swaps and cooking notes
            with st.expander("🤖 AI swaps and cooking notes"):
                for line in fav.notes.splitlines():
                    st.write(line)
        with st.expander("Ingredients"):
            for ing in fav.ingredients:
                st.write("• " + ing.raw)
        b1, b2, b3 = st.columns(3)
        b1.link_button("Open recipe", fav.url)
        if b2.button("Add ingredients to shopping list", key=f"shop_{fav.url}"):
            # Add every line; the Shopping page merges duplicates and leaves off pantry items.
            for ing in fav.ingredients:
                db.add_shopping_item(ing.raw, None, None, fav.url)
            st.toast(f"Added {len(fav.ingredients)} ingredients from '{fav.title}'")
        if b3.button("Remove from favorites", key=f"unfav_{fav.url}"):
            db.remove_rating(fav.url)
            st.rerun()
