import streamlit as st

from core import db

st.set_page_config(page_title="Favorites", page_icon="⭐")
db.init_db()
st.title("⭐ Favorites")
st.caption("Recipes you rated 4 or 5 stars.")

favorites = db.list_favorites()
if not favorites:
    st.info("Nothing here yet. Rate a recipe 4+ stars on the Find Dinner page.")

# TODO(lane B): search/filter, re-rate, remove, "cook this again" button
for fav in favorites:
    with st.container(border=True):
        st.subheader(fav.title)
        bits = ["⭐" * fav.rating]
        if fav.total_minutes:
            bits.append(f"⏱ {fav.total_minutes} min")
        if fav.source_site:
            bits.append(fav.source_site)
        st.caption(" · ".join(bits))
        with st.expander("Ingredients"):
            for ing in fav.ingredients:
                st.write("• " + ing.raw)
        st.link_button("Open recipe", fav.url)
