from core.models import Ingredient, PantryItem, Recipe, ShoppingItem
from core.shopping import (
    build_shopping_list, category_for, group_by_category, merge_shopping_items, parse_line,
)


def recipe(url, *lines):
    return Recipe(url=url, title=url, ingredients=[Ingredient(raw=x) for x in lines])


def test_parse_line_handles_fractions_ranges_and_prep_words():
    p = parse_line("1 1/2 cups all-purpose flour, sifted")
    assert (p.quantity, p.unit, p.name) == (1.5, "cup", "flour")
    assert parse_line("½ tsp salt").quantity == 0.5
    assert parse_line("2-3 cloves garlic, minced").quantity == 3
    p = parse_line("1 (14 oz) can diced tomatoes")
    assert (p.quantity, p.unit, p.name) == (1, "can", "tomato")
    assert parse_line("salt to taste").quantity is None


def test_duplicates_merge_and_sum():
    got = build_shopping_list([recipe("a", "2 onions"), recipe("b", "1 large onion, diced")], [])
    assert [(i.name, i.quantity) for i in got] == [("onion", 3)]


def test_compatible_units_convert():
    got = build_shopping_list([recipe("a", "2 tbsp olive oil"), recipe("b", "1 tsp olive oil")], [])
    assert got[0].unit == "tbsp" and abs(got[0].quantity - 2.33) < 0.01
    got = build_shopping_list([recipe("a", "500 g flour"), recipe("b", "1 kg flour")], [])
    assert (got[0].quantity, got[0].unit) == (1.5, "kg")
    got = build_shopping_list([recipe("a", "8 oz cheese"), recipe("b", "1 lb cheese")], [])
    assert (got[0].quantity, got[0].unit) == (1.5, "lb")


def test_incompatible_units_stay_separate():
    got = build_shopping_list([recipe("a", "2 cloves garlic"), recipe("b", "1 tsp garlic")], [])
    assert len(got) == 2


def test_pantry_quantity_is_subtracted():
    pantry = [PantryItem(name="flour", quantity=1, unit="cup")]
    got = build_shopping_list([recipe("a", "3 cups flour")], pantry)
    assert (got[0].quantity, got[0].unit) == (2, "cup")


def test_pantry_converts_units_when_subtracting():
    pantry = [PantryItem(name="sugar", quantity=500, unit="g")]
    got = build_shopping_list([recipe("a", "2 lb sugar")], pantry)
    assert got[0].unit == "lb" and abs(got[0].quantity - 0.9) < 0.01  # 907 g - 500 g


def test_fully_covered_items_are_omitted():
    pantry = [PantryItem(name="rice", quantity=5, unit="cup"), PantryItem(name="salt")]
    got = build_shopping_list([recipe("a", "2 cups rice", "1 tsp salt", "1 lemon")], pantry)
    assert [i.name for i in got] == ["lemon"]


def test_special_versions_are_not_covered_by_pantry():
    got = build_shopping_list([recipe("a", "1 tsp garlic powder")], [PantryItem(name="garlic")])
    assert len(got) == 1


def test_categories():
    assert category_for("chicken breast") == "Meat & seafood"
    assert category_for("garlic powder") == "Spices & seasonings"
    assert category_for("red bell pepper") == "Produce"
    assert category_for("peanut butter") == "Pantry"
    assert category_for("whole milk") == "Dairy & eggs"
    assert category_for("widget") == "Other"


def test_page_view_merges_stored_rows_and_remembers_ids():
    rows = [
        ShoppingItem(id=1, name="2 cups milk"), ShoppingItem(id=2, name="1 cup milk", checked=True),
        ShoppingItem(id=3, name="onions"),
    ]
    lines = merge_shopping_items(rows, [])
    milk = next(x for x in lines if x.name == "milk")
    assert (milk.quantity, milk.unit, milk.ids, milk.checked) == (3, "cup", [1, 2], False)
    groups = dict(group_by_category(lines))
    assert set(groups) == {"Dairy & eggs", "Produce"}


def test_units_stay_as_written_in_the_recipe():
    one = lambda line: build_shopping_list([recipe("a", line), recipe("b", line)], [])[0]
    assert (one("1 cup milk").quantity, one("1 cup milk").unit) == (2, "cup")
    assert one("2 tbsp butter").unit == "tbsp" and one("2 tbsp butter").quantity == 4  # not 0.25 cup
    assert one("250 ml cream").unit == "ml"
    assert one("2 cloves garlic").unit == "clove"
    got = build_shopping_list([recipe("a", "1 cup milk"), recipe("b", "100 ml milk")], [])
    assert got[0].unit == "cup"  # the bigger part of the total was cups


def test_spelling_and_kind_of_the_same_ingredient_still_merge():
    got = build_shopping_list([
        recipe("a", "1 tbsp olive oil", "1 tbsp unsalted butter"),
        recipe("b", "2 tablespoons extra-virgin olive oil", "2 Tbsp. butter"),
        recipe("c", "1 tablespoon extra virgin olive oil"),
    ], [])
    assert {(i.name, i.quantity, i.unit) for i in got} == {("olive oil", 4, "tbsp"), ("butter", 3, "tbsp")}
