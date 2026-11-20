from core import db
from core.models import FAVORITE_THRESHOLD

from .helpers import make_recipe


def test_profile_roundtrip_and_dedupe():
    db.add_restriction("allergy", "peanut")
    db.add_restriction("allergy", "Peanut")  # duplicate, ignored
    db.add_preference("like", "salmon")
    db.add_preference("dislike", "cilantro")
    p = db.get_profile()
    assert [(r.type, r.value) for r in p.restrictions] == [("allergy", "peanut")]
    assert p.likes == ["salmon"] and p.dislikes == ["cilantro"]

    db.remove_restriction(p.restrictions[0].id)
    db.remove_preference("like", "SALMON")
    p = db.get_profile()
    assert p.restrictions == [] and p.likes == []


def test_pantry_add_update_remove():
    db.add_pantry_item("Garlic", 3, "clove")
    db.add_pantry_item("garlic", 5, "clove")  # same item: updates
    items = db.list_pantry()
    assert len(items) == 1 and items[0].quantity == 5
    db.remove_pantry_item(items[0].id)
    assert db.list_pantry() == []


def test_save_recipe_is_upsert_by_url():
    r = make_recipe(title="Soup", lines=["1 onion"], url="https://x.test/soup")
    first = db.save_recipe(r)
    r.title = "Better Soup"
    second = db.save_recipe(r)
    assert first.id == second.id and second.title == "Better Soup"
    assert second.ingredients[0].raw == "1 onion"


def test_rating_at_threshold_makes_favorite():
    good = make_recipe(title="Good", url="https://x.test/good")
    meh = make_recipe(title="Meh", url="https://x.test/meh")
    db.add_rating(good, FAVORITE_THRESHOLD)
    db.add_rating(meh, FAVORITE_THRESHOLD - 1)
    assert [f.title for f in db.list_favorites()] == ["Good"]
    assert {r.title for r in db.list_rated_recipes()} == {"Good", "Meh"}


def test_rerating_updates_instead_of_duplicating():
    r = make_recipe(url="https://x.test/a")
    db.add_rating(r, 2)
    db.add_rating(r, 5)
    rated = db.list_rated_recipes()
    assert len(rated) == 1 and rated[0].rating == 5


def test_remove_rating_unfavorites_but_keeps_recipe():
    r = make_recipe(url="https://x.test/a")
    db.add_rating(r, 5)
    db.remove_rating(r.url)
    assert db.list_rated_recipes() == []
    assert db.get_recipe_by_url(r.url) is not None
    db.remove_rating("https://x.test/unknown")  # no error


def test_rating_must_be_1_to_5():
    import pytest

    with pytest.raises(ValueError):
        db.add_rating(make_recipe(), 6)


def test_shopping_list_flow():
    db.add_shopping_item("onions")
    db.add_shopping_item("milk")
    items = db.list_shopping_items()
    db.set_item_checked(items[0].id, True)
    db.clear_checked_items()
    assert len(db.list_shopping_items()) == 1
    db.clear_shopping_list()
    assert db.list_shopping_items() == []


def test_save_without_rating_then_rate_then_remove():
    r = make_recipe(title="Oreo Cake", url="https://x.test/oreo")
    db.save_recipe_to_favorites(r, notes="Saved as is.")
    (saved,) = db.list_saved_unrated()
    assert saved.title == "Oreo Cake" and saved.rating == 0 and saved.notes == "Saved as is."
    db.add_rating(r, 4)
    assert db.list_saved_unrated() == []  # rated now: shown with its stars instead
    assert [f.title for f in db.list_rated_recipes()] == ["Oreo Cake"]
    db.remove_rating(r.url)
    assert db.list_rated_recipes() == [] and db.list_saved_unrated() == []
