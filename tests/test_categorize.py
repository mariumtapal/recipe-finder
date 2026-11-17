from core import db
from core.categorize import DEFAULT_CATEGORY, auto_category

from .helpers import make_recipe


def rec(title, url="https://x.com/1"):
    return make_recipe(title, 10, ["1 egg"], url)


def test_auto_category_from_title():
    assert auto_category(rec("Chocolate Mug Cake")) == "Dessert"
    assert auto_category(rec("Fluffy Pancakes")) == "Breakfast"
    assert auto_category(rec("Creamy Tomato Soup")) == "Soup & stew"
    assert auto_category(rec("Garlic Butter Shrimp")) == "Seafood"
    assert auto_category(rec("Roast Chicken")) == DEFAULT_CATEGORY


def test_user_override_is_saved_and_can_be_reset():
    r = rec("Chocolate Mug Cake")
    db.add_rating(r, 5)
    assert db.get_category_overrides() == {}
    db.set_category(r.url, "Breakfast")
    assert db.get_category_overrides() == {r.url: "Breakfast"}
    db.set_category(r.url, "Main dish")  # changing again updates, not duplicates
    assert db.get_category_overrides() == {r.url: "Main dish"}
    db.set_category(r.url, None)
    assert db.get_category_overrides() == {}
