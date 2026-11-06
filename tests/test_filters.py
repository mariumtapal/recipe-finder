"""The allergen filter is the most safety-critical code in the project.
Every time you add a term to filters.py, add a test here."""
from core import filters
from core.models import Restriction, UserProfile

from .helpers import make_recipe


def profile(*restrictions, dislikes=()):
    return UserProfile(
        restrictions=[Restriction(type=t, value=v) for t, v in restrictions],
        dislikes=list(dislikes),
    )


def blocked(recipe, prof):
    return bool(filters.find_conflicts(recipe, prof))


# ---- allergies
def test_peanut_allergy_blocks_peanut_butter():
    r = make_recipe(lines=["2 tbsp peanut butter", "1 cup rice"])
    assert blocked(r, profile(("allergy", "peanut")))


def test_nut_allergy_blocks_hidden_sources():
    for line in ["1/4 cup pesto", "1 cup almond flour", "2 tbsp pine nuts", "marzipan"]:
        assert blocked(make_recipe(lines=[line]), profile(("allergy", "nuts"))), line


def test_nut_allergy_does_not_block_nutmeg():
    r = make_recipe(lines=["1 tsp nutmeg", "2 cups rice"])
    assert not blocked(r, profile(("allergy", "nuts")))


def test_egg_allergy_blocks_mayo_but_not_eggplant():
    assert blocked(make_recipe(lines=["2 tbsp mayonnaise"]), profile(("allergy", "egg")))
    assert not blocked(make_recipe(lines=["1 eggplant"]), profile(("allergy", "egg")))


def test_dairy_allergy_blocks_butter_and_cheese():
    for line in ["2 tbsp butter", "1/2 cup grated parmesan", "1 cup milk"]:
        assert blocked(make_recipe(lines=[line]), profile(("allergy", "dairy"))), line


def test_shellfish_allergy():
    assert blocked(make_recipe(lines=["300 g shrimp"]), profile(("allergy", "shellfish")))


def test_plural_and_case_insensitive():
    assert blocked(make_recipe(lines=["3 Almonds, chopped"]), profile(("allergy", "Tree Nut")))


def test_allergen_in_title_is_caught_too():
    r = make_recipe(title="Peanut Noodles", lines=["200 g noodles"])
    assert blocked(r, profile(("allergy", "peanut")))


def test_unknown_allergen_matches_word_literally():
    assert blocked(make_recipe(lines=["1 tsp mustard seeds"]), profile(("allergy", "mustard")))


# ---- diets
def test_vegetarian_blocks_meat_and_stock():
    prof = profile(("diet", "vegetarian"))
    assert blocked(make_recipe(lines=["2 chicken breasts"]), prof)
    assert blocked(make_recipe(lines=["1 cup beef stock"]), prof)
    assert not blocked(make_recipe(lines=["1 can black beans", "1 avocado"]), prof)


def test_vegan_blocks_honey_dairy_egg():
    prof = profile(("diet", "vegan"))
    for line in ["1 tbsp honey", "1/2 cup cream", "2 eggs"]:
        assert blocked(make_recipe(lines=[line]), prof), line


def test_unknown_diet_is_reported_as_unsupported():
    prof = profile(("diet", "keto"), ("diet", "vegan"))
    assert [r.value for r in filters.unsupported_restrictions(prof)] == ["keto"]


# ---- dislikes / avoid
def test_dislike_blocks_ingredient():
    r = make_recipe(lines=["1 bunch cilantro"])
    assert blocked(r, profile(dislikes=["cilantro"]))


def test_avoid_restriction():
    assert blocked(make_recipe(lines=["1 cup mushrooms"]), profile(("avoid", "mushroom")))


# ---- safety defaults
def test_no_ingredient_list_is_blocked_when_restrictions_exist():
    r = make_recipe(lines=[])
    assert blocked(r, profile(("allergy", "peanut")))


def test_no_ingredient_list_ok_without_restrictions():
    assert not blocked(make_recipe(lines=[]), profile())


def test_safe_recipe_passes():
    r = make_recipe(lines=["200 g rice", "1 tbsp olive oil", "1 clove garlic"])
    assert not blocked(r, profile(("allergy", "peanut"), ("allergy", "shellfish")))


# ---- time
def test_time_limit():
    assert filters.within_time(make_recipe(minutes=30), 30)
    assert not filters.within_time(make_recipe(minutes=31), 30)


def test_unknown_time_rejected_by_default():
    r = make_recipe(minutes=None)
    assert not filters.within_time(r, 30)
    assert filters.within_time(r, 30, allow_unknown=True)


def test_passes_filters_combines_everything():
    r = make_recipe(minutes=20, lines=["2 tbsp peanut butter"])
    assert not filters.passes_filters(r, profile(("allergy", "peanut")), 30)
    assert filters.passes_filters(r, profile(), 30)
    assert not filters.passes_filters(r, profile(), 10)
