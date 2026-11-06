import streamlit as st

from core import db

st.set_page_config(page_title="Pantry", page_icon="🥫")
db.init_db()
st.title("🥫 Pantry")
st.caption("What you have on hand. Recipes that use these score higher, and they're left off your shopping list.")

for item in db.list_pantry():
    c1, c2 = st.columns([4, 1])
    amount = f" ({item.quantity:g} {item.unit or ''})".replace(" )", ")") if item.quantity else ""
    c1.write(f"**{item.name}**{amount}")
    if c2.button("Remove", key=f"rm_pantry_{item.id}"):
        db.remove_pantry_item(item.id)
        st.rerun()

with st.form("add_pantry", clear_on_submit=True):
    name = st.text_input("Ingredient")
    c1, c2 = st.columns(2)
    quantity = c1.number_input("Quantity (0 = don't track)", min_value=0.0, value=0.0, step=1.0)
    unit = c2.text_input("Unit (optional)", placeholder="g, cups, cloves...")
    if st.form_submit_button("Add") and name.strip():
        db.add_pantry_item(name, quantity or None, unit.strip() or None)
        st.rerun()
