import streamlit as st

from core import db, filters, preferences

import ui

db.init_db()
ui.page_header("👤", "Your profile", "Tell me what you love, what you skip, and what is off-limits.", "lavender")

profile = db.get_profile()

unsupported = filters.unsupported_restrictions(profile)
if unsupported:
    names = ", ".join(r.value for r in unsupported)
    st.warning(
        f"These diets can't be checked automatically yet: **{names}**. "
        "Recipes will NOT be filtered for them. Check ingredients yourself."
    )

# ---- restrictions
st.subheader("Allergies, diets and foods to avoid")
st.caption("Allergies are checked by code against every recipe's ingredient list. This is a helper, not medical advice: always read ingredients yourself.")
for r in profile.restrictions:
    c1, c2 = st.columns([4, 1])
    c1.write(f"**{r.type.title()}:** {r.value}")
    if c2.button("Remove", key=f"rm_restriction_{r.id}"):
        db.remove_restriction(r.id)
        st.rerun()

with st.form("add_restriction", clear_on_submit=True):
    rtype = st.selectbox("Type", ["allergy", "diet", "avoid"])
    value = st.text_input("What? (e.g. peanut, vegetarian, mushrooms)")
    if st.form_submit_button("Add") and value.strip():
        db.add_restriction(rtype, value)
        st.rerun()


# ---- likes / dislikes
def preference_section(kind: str, title: str, items: list[str], placeholder: str):
    st.subheader(title)
    terms = preferences.cached_terms(items)  # what the AI understood (no AI call here)
    for item in items:
        c1, c2 = st.columns([4, 1])
        c1.write(item)
        extra = [w for w in terms.get(item, []) if w != item.lower()]
        c1.caption(
            "🤖 I look for: " + ", ".join(extra[:12]) + (" …" if len(extra) > 12 else "")
            if extra else "🤖 I'll work out what this means on your next search."
        )
        if c2.button("Remove", key=f"rm_{kind}_{item}"):
            db.remove_preference(kind, item)
            st.rerun()
    with st.form(f"add_{kind}", clear_on_submit=True):
        new = st.text_input(f"Add to {title.lower()}", placeholder=placeholder)
        if st.form_submit_button("Add") and new.strip():
            db.add_preference(kind, new)
            st.rerun()


preference_section("like", "Likes", profile.likes, "e.g. salmon, spicy food, Thai")
preference_section("dislike", "Dislikes", profile.dislikes, "e.g. cilantro, olives")
st.caption("Dislikes are soft: recipes containing them still show up (lower in the list, labelled), and you can ask AI to swap the ingredient.")
