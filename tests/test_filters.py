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


# ---- kosher (every forbidden term is tested via parametrize)
import pytest  # noqa: E402


@pytest.mark.parametrize("term", filters.KOSHER_FORBIDDEN)
def test_kosher_blocks_every_forbidden_term(term):
    assert blocked(make_recipe(lines=[f"1 cup {term}"]), profile(("diet", "kosher")))


def test_kosher_blocks_non_kosher_fish_but_allows_salmon():
    prof = profile(("diet", "kosher"))
    assert blocked(make_recipe(lines=["2 catfish fillets"]), prof)
    assert not blocked(make_recipe(lines=["2 salmon fillets", "1 lemon"]), prof)


def test_kosher_blocks_meat_with_dairy():
    r = make_recipe(lines=["2 chicken breasts", "2 tbsp butter"])
    details = filters.find_conflict_details(r, profile(("diet", "kosher")))
    assert {c.kind for c in details} == {"kosher-mixing"}
    assert len(details) == 2  # both sides listed, so the user can pick which to swap


@pytest.mark.parametrize(
    "lines",
    [["2 chicken breasts", "1 tbsp olive oil"], ["200 g pasta", "1/2 cup parmesan"], ["2 salmon fillets", "2 tbsp butter"]],
)
def test_kosher_allows_meat_only_dairy_only_and_fish_with_dairy(lines):
    assert not blocked(make_recipe(lines=lines), profile(("diet", "kosher")))


def test_kosher_meat_meal_blocks_dairy_lines_only():
    r = make_recipe(lines=["2 chicken breasts", "2 tbsp butter", "1 onion"])
    c = filters.find_conflict_details(r, profile(("diet", "kosher")), kosher_style="meat")
    assert [x.line for x in c] == ["2 tbsp butter"]


def test_kosher_dairy_meal_blocks_meat_lines_only():
    r = make_recipe(lines=["1 cup chicken stock", "1/2 cup cream"])
    c = filters.find_conflict_details(r, profile(("diet", "kosher")), kosher_style="dairy")
    assert [x.line for x in c] == ["1 cup chicken stock"]


def test_kosher_accepts_substitutes():
    prof = profile(("diet", "kosher"))
    for line in ["4 slices turkey bacon", "1 tbsp kosher gelatin", "2 beef sausages"]:
        assert not blocked(make_recipe(lines=[line]), prof), line
    # meat meal with a non-dairy substitute is fine
    r = make_recipe(lines=["2 chicken breasts", "2 tbsp dairy-free butter"])
    assert not blocked(r, prof)


def test_ham_does_not_match_graham():
    assert not blocked(make_recipe(lines=["1 cup graham crackers"]), profile(("diet", "kosher")))


# ---- halal (every forbidden term is tested via parametrize)
@pytest.mark.parametrize("term", filters.HALAL_FORBIDDEN)
def test_halal_blocks_every_forbidden_term(term):
    assert blocked(make_recipe(lines=[f"1 cup {term}"]), profile(("diet", "halal")))


def test_halal_allows_wine_vinegar_and_halal_sausage():
    prof = profile(("diet", "halal"))
    for line in ["2 tbsp red wine vinegar", "1 tbsp sherry vinegar", "4 halal sausages", "1 tbsp halal gelatin"]:
        assert not blocked(make_recipe(lines=[line]), prof), line


def test_halal_allows_chicken_and_shrimp():
    assert not blocked(make_recipe(lines=["2 chicken thighs", "200 g shrimp"]), profile(("diet", "halal")))


# ---- pescatarian / vegetarian substitutes
def test_pescatarian_allows_fish_blocks_meat():
    prof = profile(("diet", "pescatarian"))
    assert not blocked(make_recipe(lines=["2 salmon fillets"]), prof)
    assert blocked(make_recipe(lines=["4 slices bacon"]), prof)


def test_vegetarian_accepts_plant_based_substitutes_and_vegetable_broth():
    prof = profile(("diet", "vegetarian"))
    for line in ["1 cup vegetable broth", "4 vegan sausages", "200 g plant-based chicken"]:
        assert not blocked(make_recipe(lines=[line]), prof), line


def test_vegetarian_still_blocks_chicken_stock():
    assert blocked(make_recipe(lines=["1 cup chicken stock"]), profile(("diet", "vegetarian")))


def test_substitute_does_not_excuse_plain_mention_on_same_line():
    prof = profile(("diet", "vegan"))
    assert blocked(make_recipe(lines=["2 tbsp butter (or vegan butter)"]), prof)


# ---- allergy substitutes: only an explicit "<allergen>-free" label counts
def test_allergy_free_labels_excuse_the_allergen():
    assert not blocked(make_recipe(lines=["2 tbsp dairy-free butter"]), profile(("allergy", "dairy")))
    assert not blocked(make_recipe(lines=["1/4 cup nut-free pesto"]), profile(("allergy", "nuts")))
    assert not blocked(make_recipe(lines=["200 g gluten-free pasta"]), profile(("allergy", "gluten")))


def test_allergy_not_excused_by_vegan_or_other_free_label():
    assert blocked(make_recipe(lines=["1/4 cup vegan pesto"]), profile(("allergy", "nuts")))
    assert blocked(make_recipe(lines=["2 tbsp gluten-free soy sauce"]), profile(("allergy", "soy")))


def test_dislikes_are_never_excused():
    assert blocked(make_recipe(lines=["1 cup vegan cheese"]), profile(dislikes=["cheese"]))


# ---- conflict details
def test_title_only_conflict_is_not_adaptable():
    r = make_recipe(title="Peanut Noodles", lines=["200 g noodles"])
    (c,) = filters.find_conflict_details(r, profile(("allergy", "peanut")))
    assert c.in_title_only and not c.adaptable


def test_every_offending_line_is_listed():
    r = make_recipe(lines=["4 slices bacon", "1 cup chicken stock", "1 onion"])
    c = filters.find_conflict_details(r, profile(("diet", "vegetarian")))
    assert sorted(x.line for x in c) == ["1 cup chicken stock", "4 slices bacon"]
    assert all(x.adaptable for x in c)


def test_missing_ingredients_not_adaptable():
    (c,) = filters.find_conflict_details(make_recipe(lines=[]), profile(("diet", "kosher")))
    assert not c.adaptable


# ---- foods that only LOOK like an allergen/diet word (every phrase tested)
_NOT_REALLY_CASES = [(term, phrase) for term, phrases in filters.NOT_REALLY.items() for phrase in phrases]
_RESTRICTION_FOR_TERM = {
    "flour": ("allergy", "gluten"), "pasta": ("allergy", "gluten"), "noodle": ("allergy", "gluten"),
    "spaghetti": ("allergy", "gluten"), "tortilla": ("allergy", "gluten"),
    "vermicelli": ("allergy", "gluten"), "cracker": ("allergy", "gluten"), "cake": ("allergy", "gluten"),
    "roll": ("allergy", "gluten"), "shells": ("allergy", "gluten"),
    **{shape: ("allergy", "gluten") for shape in filters._PASTA_WORDS},
    "milk": ("allergy", "dairy"), "cream": ("allergy", "dairy"), "butter": ("allergy", "dairy"),
    "broth": ("diet", "vegetarian"), "stock": ("diet", "vegetarian"),
    "wine": ("diet", "halal"), "sherry": ("diet", "halal"),
}


def test_every_not_really_term_has_a_test_restriction():
    assert set(filters.NOT_REALLY) <= set(_RESTRICTION_FOR_TERM)


@pytest.mark.parametrize("term,phrase", _NOT_REALLY_CASES)
def test_not_really_phrase_is_allowed(term, phrase):
    prof = profile(_RESTRICTION_FOR_TERM[term])
    assert not blocked(make_recipe(lines=[f"1 cup {phrase}"]), prof), phrase


@pytest.mark.parametrize("term", list(filters.NOT_REALLY))
def test_plain_word_is_still_blocked(term):
    assert blocked(make_recipe(lines=[f"1 cup {term}"]), profile(_RESTRICTION_FOR_TERM[term]))


def test_kosher_meat_meal_allows_coconut_milk():
    r = make_recipe(lines=["2 chicken thighs", "1 can coconut milk"])
    assert not blocked(r, profile(("diet", "kosher")))


@pytest.mark.parametrize(
    "line",
    [
        "1 2/3 tbsp gluten free 1:1 flour",
        "2 cups gluten-free all-purpose flour",
        "1 cup flour (gluten-free)",
        "1 cup flour, gluten free",
        "200 g gluten-free spaghetti",
    ],
)
def test_gluten_free_labels_in_real_world_formats(line):
    assert not blocked(make_recipe(lines=[line]), profile(("allergy", "gluten")))


@pytest.mark.parametrize(
    "line",
    [
        "1 cup oat flour",  # oats are often cross-contaminated: needs a label
        "gluten-free bread and wheat flour",  # the wheat is not excused
        "1 cup almond flour and 1 cup all-purpose flour",
        "1 cup buckwheat flour mixed with wheat flour",
    ],
)
def test_gluten_still_blocked_when_not_clearly_free(line):
    assert blocked(make_recipe(lines=[line]), profile(("allergy", "gluten")))


def test_almond_flour_still_blocked_for_nut_allergy():
    assert blocked(make_recipe(lines=["1 cup almond flour"]), profile(("allergy", "nuts")))


def test_peanut_butter_ok_for_dairy_but_not_peanut_allergy():
    r = make_recipe(lines=["2 tbsp peanut butter"])
    assert not blocked(r, profile(("allergy", "dairy")))
    assert blocked(r, profile(("allergy", "peanut")))


def test_vegan_label_cannot_excuse_other_food_on_same_line():
    assert blocked(make_recipe(lines=["1 tbsp vegan butter and 2 chicken thighs"]), profile(("diet", "vegan")))


def test_vegan_shredded_cheese_ok_for_vegan():
    assert not blocked(make_recipe(lines=["1 cup vegan shredded mozzarella cheese"]), profile(("diet", "vegan")))


def test_vegan_label_does_not_cross_food_families():
    assert blocked(make_recipe(lines=["2 cups vegan butter chicken sauce"]), profile(("diet", "vegan")))


def test_dairy_free_shredded_mozzarella_ok_for_dairy_allergy():
    r = make_recipe(lines=["1 cup dairy-free shredded mozzarella cheese"])
    assert not blocked(r, profile(("allergy", "dairy")))


def test_dislikes_are_soft_in_passes_filters():
    r = make_recipe(minutes=20, lines=["1 bunch cilantro"])
    assert filters.passes_filters(r, profile(dislikes=["cilantro"]), 30)
    assert not filters.passes_filters(r, profile(("avoid", "cilantro")), 30)  # avoid stays hard


# ---- "or" choices, cooking water, titles
@pytest.mark.parametrize(
    "line",
    [
        "1 pound spaghetti pasta (regular or gluten-free)",
        "1 pound gluten-free spaghetti (or normal spaghetti if you're not gluten-free)",
    ],
)
def test_line_offering_a_gluten_free_choice_is_soft(line):
    (c,) = filters.find_conflict_details(make_recipe(lines=[line]), profile(("allergy", "gluten")))
    assert c.kind == "choose-option" and not c.hard


def test_vegetable_or_chicken_broth_is_soft_for_vegetarian():
    (c,) = filters.find_conflict_details(make_recipe(lines=["1 cup vegetable or chicken broth"]),
                                         profile(("diet", "vegetarian")))
    assert c.kind == "choose-option"


@pytest.mark.parametrize(
    "line,restriction",
    [
        ("2 tbsp butter or margarine", ("allergy", "dairy")),  # margarine can contain dairy
        ("1 cup flour or bread crumbs", ("allergy", "gluten")),
        ("1 cup chicken or beef broth", ("diet", "vegetarian")),
    ],
)
def test_or_without_a_clearly_safe_choice_stays_hard(line, restriction):
    assert not filters.passes_filters(make_recipe(lines=[line]), profile(restriction), 60)


def test_pasta_water_is_not_counted_as_gluten():
    r = make_recipe(lines=["200 g gluten-free penne", "1/2 cup reserved pasta water"])
    assert not blocked(r, profile(("allergy", "gluten")))


def test_title_mention_ok_when_ingredient_is_labelled():
    r = make_recipe(title="Gluten Free Garlic Spaghetti (Spaghetti Aglio e Olio)",
                    lines=["12 oz gluten-free spaghetti", "4 cloves garlic"])
    assert not blocked(r, profile(("allergy", "gluten")))


def test_title_mention_still_blocks_when_ingredient_not_labelled():
    r = make_recipe(title="Peanut Noodles", lines=["200 g rice noodles", "3 tbsp sauce"])
    assert blocked(r, profile(("allergy", "peanut")))



# ---- every gluten term (pasta shapes, grains, baked goods) is tested
@pytest.mark.parametrize("term", filters.ALLERGEN_TERMS["gluten"])
def test_gluten_allergy_blocks_every_term(term):
    assert blocked(make_recipe(lines=[f"1 cup {term}"]), profile(("allergy", "gluten")))


@pytest.mark.parametrize("line", ["1 pound dried linguine", "12 oz penne rigate", "1 cup orzo", "2 cups egg noodles"])
def test_gluten_blocks_real_pasta_lines(line):
    assert blocked(make_recipe(lines=[line]), profile(("allergy", "gluten")))


@pytest.mark.parametrize("line", ["12 oz gluten-free penne", "1 lb gluten free linguine", "8 oz brown rice spaghetti"])
def test_gluten_free_pasta_shapes_pass(line):
    assert not blocked(make_recipe(lines=[line]), profile(("allergy", "gluten")))


def test_conditional_gluten_free_is_a_reminder_not_a_silent_pass():
    r = make_recipe(lines=["7-9 oz pasta (gluten-free if you want the dish to be GF)"])
    (c,) = filters.find_conflict_details(r, profile(("allergy", "gluten")))
    assert c.kind == "choose-option"


def test_rolled_oats_not_matched_as_roll():
    assert not filters.contains_term("1 cup rolled oats", "roll")


# ---- "X-free", "no X", "without X" mean the food is absent
@pytest.mark.parametrize(
    "title", ["5 Minute Garlic-Free Pesto Sauce", "No Garlic Pesto Recipe", "Pesto without garlic", "Garlic free pesto"]
)
def test_negated_mentions_are_not_dislike_hits(title):
    r = make_recipe(title=title, lines=["2 cups basil", "1/4 cup olive oil"])
    assert not blocked(r, profile(dislikes=["garlic"]))


def test_negation_does_not_hide_a_real_mention():
    r = make_recipe(title="Garlic-Free Pesto", lines=["2 cups basil", "1 clove garlic (optional)"])
    assert blocked(r, profile(dislikes=["garlic"]))


def test_no_peanuts_note_in_a_line_is_not_a_peanut_hit():
    r = make_recipe(lines=["3 tbsp sauce (no peanuts)"])
    assert not blocked(r, profile(("allergy", "peanut")))


def test_labelled_title_does_not_block_but_lines_are_still_checked():
    lines_ok = ["1 lb chicken", "12 oz box of gluten free spaghetti"]
    r = make_recipe(title="Gluten Free Lemon Butter Chicken Pasta", lines=lines_ok)
    assert not blocked(r, profile(("allergy", "gluten")))
    r_bad = make_recipe(title="Gluten Free Lemon Butter Chicken Pasta", lines=lines_ok + ["2 tbsp flour"])
    assert blocked(r_bad, profile(("allergy", "gluten")))


def test_other_allergy_label_in_title_does_not_excuse():
    r = make_recipe(title="Gluten-Free Peanut Noodles", lines=["200 g rice noodles"])
    assert blocked(r, profile(("allergy", "peanut")))


# ---- a "gluten-free" label covers the whole ingredient name (brands, descriptions)
@pytest.mark.parametrize("line", [
    "20 gluten free oreo cookies",
    "1 package gluten-free Oreo sandwich cookies, crushed",
    "2 cups crushed gluten free chocolate sandwich cookies",
    "1 cup gluten-free cookie crumbs",
    "1 box gluten-free yellow cake mix",
])
def test_label_covers_brand_and_description_words(line):
    r = make_recipe(title="Gluten Free Oreo Cake", lines=[line])
    assert not blocked(r, profile(("allergy", "gluten")))


@pytest.mark.parametrize("line", [
    "gluten-free oreo cookies and graham crackers",  # the label stops at "and"
    "1 cup gluten free oats, 1 cup wheat flour",      # ... and at a comma
    "2 cups oreo cookies",                            # no label at all
])
def test_label_does_not_reach_other_ingredients(line):
    assert blocked(make_recipe(lines=[line]), profile(("allergy", "gluten")))


def test_labelled_choice_in_parentheses_is_a_reminder():
    (c,) = filters.find_conflict_details(make_recipe(lines=["24 Oreo cookies (use gluten-free Oreos)"]),
                                         profile(("allergy", "gluten")))
    assert c.kind == "choose-option" and not c.hard


def test_dish_word_in_title_is_not_a_hidden_ingredient():
    r = make_recipe(title="Oreo Cake", lines=["2 cups gluten-free flour", "20 gluten-free oreos"])
    assert not blocked(r, profile(("allergy", "gluten")))
    r2 = make_recipe(title="Malt Cake", lines=["2 cups gluten-free flour"])  # malt IS an ingredient word
    assert blocked(r2, profile(("allergy", "gluten")))
