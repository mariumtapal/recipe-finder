"""Home page of Nibble Nook (shown as "Home" in the menu; see app.py)."""
import os
from pathlib import Path

import streamlit as st

from core import db, llm

db.init_db()

PICTURE = Path(__file__).parent / "assets" / "nibble_nook.svg"
COOKIE = (Path(__file__).parent / "assets" / "nibbled_cookie.svg").read_text()

left, right = st.columns([3, 2], vertical_alignment="center")
with left:
    # A nibbled cookie next to the name (inline SVG so it stays crisp at any size)
    st.markdown(
        "<div style='display:flex; align-items:center; gap:14px; margin-bottom:0.4rem'>"
        f"<div style='width:76px; flex-shrink:0'>{COOKIE}</div>"
        "<h1 style='margin:0; padding:0'>Nibble Nook</h1></div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        "#### Your cozy little kitchen helper 💕\n"
        "Tell me what you're craving and how much time you have. I'll find **real recipes** "
        "from around the web that fit your tastes, your diet, and what's already in your pantry."
    )
with right:
    st.image(str(PICTURE))  # natural size (360 px wide); works on old and new Streamlit

st.subheader("How it works")
steps = [
    ("👤", "1. Tell me about you", "Add allergies, diets, foods you love and foods you'd rather skip.",
     "pages/1_Profile.py", "Go to Profile"),
    ("🥕", "2. Peek in your pantry", "Add what you already have, so I can pick recipes that use it.",
     "pages/2_Pantry.py", "Go to Pantry"),
    ("🧑‍🍳", "3. Pick your mood", "Say what you're in the mood for (\"cozy soup\", \"quick pasta\") "
     "and how many minutes you have. I'll bring back up to 5 recipes.",
     "pages/3_Find_Dinner.py", "Find Recipe"),
    ("⭐", "4. Rate & shop", "Rate what you cooked (4–5 stars saves it to Favorites) and add "
     "missing ingredients to your Shopping List.",
     "pages/4_Favorites.py", "See Favorites"),
]
cols = st.columns(2)
for i, (icon, title, text, page, link) in enumerate(steps):
    with cols[i % 2].container(border=True):
        st.markdown(f"### {icon}\n**{title}**\n\n{text}")
        st.page_link(page, label=link, icon="➡️")

st.info(
    "✨ **Tip:** On the Find Recipe page, tick *\"Also show recipes that AI could adapt\"* and I'll "
    "suggest swaps to make a recipe kosher, vegetarian, or allergy-friendly."
)
st.caption(
    "🛡️ I check allergies and diets with careful rules, but I'm a helper, not a doctor. "
    "Always read the ingredient labels yourself."
)

with st.expander("Behind the scenes"):
    if os.getenv("USE_FAKE_RECOMMEND", "0") == "1":
        st.write("🧪 Using **sample recipes** (`USE_FAKE_RECOMMEND=1` in `.env`).")
    st.write("🤖 AI helper:", "✅ ready" if llm._providers() else "❌ add `LLM_API_KEY` to `.env`")
    st.write("🌐 Web search:", "✅ ready" if os.getenv("TAVILY_API_KEY") else "❌ add `TAVILY_API_KEY` to `.env`")
