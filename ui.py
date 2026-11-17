"""Nibble Nook's look: fonts, pastel gradients, card and button styles, page banners.

UI-only helpers (Streamlit), so this lives next to app.py, not in core/.
apply_style() runs once per rerun from app.py, so every page gets it.
"""
import html

import streamlit as st

# Pastel pairs for the banner gradients, one per page.
PALETTES = {
    "pink": ("#FFD6E7", "#E9DDFF"),
    "lavender": ("#E9DDFF", "#D6ECFF"),
    "mint": ("#D4F3E6", "#FFF3C4"),
    "peach": ("#FFE0CC", "#FFD6E7"),
    "butter": ("#FFF3C4", "#FFE0CC"),
    "sky": ("#D6ECFF", "#D4F3E6"),
}

_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Fredoka:wght@500;600&family=Quicksand:wght@500;600;700&display=swap');

/* page: soft cream-to-blush gradient */
.stApp {
  background: linear-gradient(180deg, #FFF8F3 0%, #FFF1F6 55%, #F5F0FF 100%) fixed;
}
.stApp, .stApp p, .stApp li, .stApp label, .stApp input, .stApp textarea, .stApp button {
  font-family: 'Quicksand', sans-serif;
}
.stApp h1, .stApp h2, .stApp h3, .stApp h4 {
  font-family: 'Fredoka', 'Quicksand', sans-serif;
  color: #B5527F;
  letter-spacing: 0.2px;
}

/* menu: mint-to-lavender */
[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #E3F6EC 0%, #EEE8FF 100%);
}
[data-testid="stSidebarNav"] a {
  border-radius: 999px;
  margin: 2px 6px;
}

/* bordered containers become soft cards */
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]) {
  background: rgba(255, 255, 255, 0.78);
  border: 2px solid #F7D6E4 !important;
  border-radius: 22px !important;
  box-shadow: 0 6px 18px rgba(230, 138, 174, 0.14);
}

/* pill buttons with a pastel gradient */
.stButton > button, .stFormSubmitButton > button, .stLinkButton > a, [data-testid="stPageLink"] a {
  border-radius: 999px !important;
  border: none !important;
  background: linear-gradient(135deg, #FFD6E7, #E9DDFF) !important;
  color: #4A3F4B !important;
  font-weight: 700 !important;
  padding: 0.35rem 1.1rem !important;
  box-shadow: 0 3px 8px rgba(181, 82, 127, 0.15);
  transition: transform 0.12s ease, box-shadow 0.12s ease;
}
.stButton > button:hover, .stFormSubmitButton > button:hover, .stLinkButton > a:hover,
[data-testid="stPageLink"] a:hover {
  transform: translateY(-2px);
  box-shadow: 0 6px 14px rgba(181, 82, 127, 0.25);
}
.stButton > button[kind="primary"] {
  background: linear-gradient(135deg, #F7A8C8, #C9B8F5) !important;
}

/* rounder inputs, alerts and expanders */
[data-baseweb="input"], [data-baseweb="textarea"], [data-baseweb="select"] > div {
  border-radius: 14px !important;
}
[data-testid="stAlert"], [data-testid="stExpander"] details {
  border-radius: 18px !important;
}

/* page banner */
.nn-banner {
  display: flex; align-items: center; gap: 18px;
  padding: 18px 24px; margin: 0 0 18px 0;
  border-radius: 26px;
  box-shadow: 0 8px 20px rgba(181, 82, 127, 0.15);
}
.nn-emoji {
  font-size: 2.4rem; line-height: 1;
  background: rgba(255, 255, 255, 0.85);
  border-radius: 50%; width: 64px; height: 64px;
  display: flex; align-items: center; justify-content: center;
  flex-shrink: 0;
}
.nn-title {
  font-family: 'Fredoka', 'Quicksand', sans-serif;
  font-size: 2rem; font-weight: 600; color: #8E3B63; line-height: 1.15;
}
.nn-sub { font-family: 'Quicksand', sans-serif; font-size: 1rem; color: #5B4B5E; margin-top: 4px; }
</style>
"""


def apply_style() -> None:
    """Inject the shared CSS. Call once per run, from app.py."""
    st.markdown(_CSS, unsafe_allow_html=True)


def page_header(emoji: str, title: str, subtitle: str = "", palette: str = "pink") -> None:
    """A rounded pastel banner at the top of a page, in place of st.title()."""
    start, end = PALETTES.get(palette, PALETTES["pink"])
    sub = f"<div class='nn-sub'>{html.escape(subtitle)}</div>" if subtitle else ""
    st.markdown(
        f"<div class='nn-banner' style='background: linear-gradient(135deg, {start}, {end});'>"
        f"<div class='nn-emoji'>{html.escape(emoji)}</div>"
        f"<div><div class='nn-title'>{html.escape(title)}</div>{sub}</div></div>",
        unsafe_allow_html=True,
    )
