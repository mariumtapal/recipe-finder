"""Smoke tests: every page must render without exceptions, with and without data.
Uses Streamlit's headless AppTest."""
import glob
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from core import db

from .helpers import make_recipe

ROOT = Path(__file__).resolve().parents[1]
PAGES = [str(ROOT / "app.py")] + sorted(glob.glob(str(ROOT / "pages" / "*.py")))


@pytest.mark.parametrize("page", PAGES)
def test_page_renders_empty(page):
    at = AppTest.from_file(page, default_timeout=20).run()
    assert not at.exception, at.exception


@pytest.mark.parametrize("page", PAGES)
def test_page_renders_with_data(page):
    db.add_restriction("allergy", "peanut")
    db.add_restriction("diet", "keto")
    db.add_preference("like", "salmon")
    db.add_pantry_item("garlic", 3, "clove")
    db.add_rating(make_recipe(title="Fav", url="https://x.test/fav"), 5)
    db.add_shopping_item("onions")
    at = AppTest.from_file(page, default_timeout=20).run()
    assert not at.exception, at.exception


def test_find_dinner_shows_sample_results():
    at = AppTest.from_file(str(ROOT / "pages" / "3_Find_Dinner.py"), default_timeout=20).run()
    at.text_input[0].input("fish")
    at.button[0].click()  # the form's submit button
    at.run()  # inputs inside a form only apply when submitted together
    assert not at.exception, at.exception
    assert len(at.subheader) >= 1
