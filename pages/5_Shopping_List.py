import streamlit as st

from core import db
from core.shopping import group_by_category, merge_shopping_items

st.set_page_config(page_title="Shopping list", page_icon="🛒")
db.init_db()
st.title("🛒 Shopping list")
st.caption("Duplicates are merged, units added up, and anything already in your pantry is left off.")

# Stored rows are one per recipe line; the page shows them merged and grouped.
lines = merge_shopping_items(db.list_shopping_items(), db.list_pantry())
if not lines:
    st.info("Empty. Use 'Add missing to shopping list' on a recipe in Find Dinner.")

for category, group in group_by_category(lines):
    st.subheader(category)
    for line in group:
        key = "chk_" + "_".join(map(str, line.ids))
        checked = st.checkbox(line.label.capitalize(), value=line.checked, key=key)
        if checked != line.checked:
            for item_id in line.ids:
                db.set_item_checked(item_id, checked)
            st.rerun()

if lines:
    st.divider()
    c1, c2 = st.columns(2)
    if c1.button("Remove checked items"):
        db.clear_checked_items()
        st.rerun()
    if c2.button("Clear whole list"):
        db.clear_shopping_list()
        st.rerun()
    text = []
    for category, group in group_by_category(lines):
        text.append(category.upper())
        text += [("[x] " if ln.checked else "[ ] ") + ln.label for ln in group]
        text.append("")
    st.download_button("Download as text", "\n".join(text), file_name="shopping-list.txt")
