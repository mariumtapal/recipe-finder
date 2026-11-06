"""Home page. Run the app with:  streamlit run app.py"""
import os

import streamlit as st

from core import db, llm

st.set_page_config(page_title="Dinner Agent", page_icon="🍽️")
db.init_db()

st.title("🍽️ Dinner Agent")
st.write(
    "Tell it what you're in the mood for and how long you have. It finds recipe ideas "
    "that fit your tastes, restrictions and pantry, remembers what you loved, and "
    "builds your shopping list."
)

st.subheader("Get started")
st.markdown(
    "1. **Profile**: add allergies, diets, likes and dislikes\n"
    "2. **Pantry**: list what you have on hand\n"
    "3. **Find Dinner**: ask for ideas\n"
    "4. **Favorites** and **Shopping List** fill in as you rate and plan"
)

st.subheader("Status")
if os.getenv("USE_FAKE_RECOMMEND", "0") == "1":
    st.info("Using **sample recipes** (USE_FAKE_RECOMMEND=1). Turn it off in `.env` once the real pipeline is built.")
st.write("LLM configured:", "✅" if llm._providers() else "❌ (set LLM_API_KEY in .env)")
st.write("Web search configured:", "✅" if os.getenv("TAVILY_API_KEY") else "❌ (set TAVILY_API_KEY in .env)")
