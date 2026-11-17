"""Nibble Nook: the app's entry point and menu. Run with:  streamlit run app.py

st.navigation lets us name the menu items ourselves; without it Streamlit
labels this file "app". The home page itself lives in home.py.
"""
import sys
from pathlib import Path

import streamlit as st

import ui

APP_NAME = "Nibble Nook"

st.set_page_config(page_title=APP_NAME, page_icon="🧺")

# The code uses Python 3.10+ syntax (e.g. `str | None`); on older Python every page
# would crash with a confusing TypeError, so say what's wrong instead.
if sys.version_info < (3, 10):
    st.error(
        f"Nibble Nook needs Python 3.10 or newer, but this is Python {sys.version.split()[0]}. "
        "Delete the .venv folder and create it again with a newer Python (see the README, step 1)."
    )
    st.stop()

ui.apply_style()
st.logo(str(Path(__file__).parent / "assets" / "logo.svg"), size="large")

nav = st.navigation(
    [
        st.Page("home.py", title="Home", icon="🏠", default=True),
        st.Page("pages/1_Profile.py", title="Profile", icon="👤"),
        st.Page("pages/2_Pantry.py", title="Pantry", icon="🥫"),
        st.Page("pages/3_Find_Dinner.py", title="Find Recipe", icon="🧑‍🍳"),
        st.Page("pages/4_Favorites.py", title="Favorites", icon="⭐"),
        st.Page("pages/5_Shopping_List.py", title="Shopping List", icon="🛒"),
    ]
)
nav.run()
