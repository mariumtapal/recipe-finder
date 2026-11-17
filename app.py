"""Nibble Nook: the app's entry point and menu. Run with:  streamlit run app.py

st.navigation lets us name the menu items ourselves; without it Streamlit
labels this file "app". The home page itself lives in home.py.
"""
from pathlib import Path

import streamlit as st

import ui

APP_NAME = "Nibble Nook"

st.set_page_config(page_title=APP_NAME, page_icon="🧺")
ui.apply_style()
st.logo(str(Path(__file__).parent / "assets" / "logo.svg"), size="large")

nav = st.navigation(
    [
        st.Page("home.py", title="Home", icon="🏠", default=True),
        st.Page("pages/1_Profile.py", title="Profile", icon="👤"),
        st.Page("pages/2_Pantry.py", title="Pantry", icon="🥫"),
        st.Page("pages/3_Find_Dinner.py", title="Find Dinner", icon="🍳"),
        st.Page("pages/4_Favorites.py", title="Favorites", icon="⭐"),
        st.Page("pages/5_Shopping_List.py", title="Shopping List", icon="🛒"),
    ]
)
nav.run()
