import streamlit as st

from core import db

import ui

db.init_db()
ui.page_header("🛒", "Shopping list", "Everything you still need. Tick items off as you shop.", "sky")

# TODO(lane B): merge duplicates, convert units, subtract pantry quantities,
# group by category (see core/shopping.py)
items = db.list_shopping_items()
if not items:
    st.info("Empty. Use 'Add missing to shopping list' on a recipe in Find Dinner.")

for item in items:
    label = item.name + (f"  ·  {item.quantity:g} {item.unit or ''}".rstrip() if item.quantity else "")
    checked = st.checkbox(label, value=item.checked, key=f"chk_{item.id}")
    if checked != item.checked:
        db.set_item_checked(item.id, checked)
        st.rerun()

if items:
    c1, c2 = st.columns(2)
    if c1.button("Remove checked items"):
        db.clear_checked_items()
        st.rerun()
    if c2.button("Clear whole list"):
        db.clear_shopping_list()
        st.rerun()
    st.download_button(
        "Download as text",
        "\n".join(("[x] " if i.checked else "[ ] ") + i.name for i in items),
        file_name="shopping-list.txt",
    )
