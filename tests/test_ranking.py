from core import ranking
from core.models import PantryItem

from .helpers import make_recipe


def test_split_by_pantry_matches_whole_words():
    recipe = make_recipe(lines=["2 cloves garlic, minced", "1 lemon", "200 g salmon"])
    have, need = ranking.split_by_pantry(recipe, [PantryItem(name="garlic"), PantryItem(name="salt")])
    assert [i.raw for i in have] == ["2 cloves garlic, minced"]
    assert len(need) == 2


def test_score_prefers_recipes_you_can_mostly_make():
    pantry = [PantryItem(name="rice"), PantryItem(name="garlic")]
    easy = make_recipe(title="easy", lines=["1 cup rice", "1 clove garlic"])
    hard = make_recipe(title="hard", lines=["1 lobster", "1 truffle"])
    assert ranking.score_recipe(easy, pantry, []) > ranking.score_recipe(hard, pantry, [])


import pytest  # noqa: E402


@pytest.mark.parametrize(
    "pantry,line",
    [
        ("butter", "2 tbsp unsalted butter"),
        ("flour", "2 cups all-purpose flour"),
        ("garlic", "3 cloves garlic, minced"),
        ("milk", "1 cup whole milk"),
        ("dairy-free butter", "2 tbsp dairy-free butter"),
        ("gluten free flour", "1 cup gluten free flour"),
        ("coconut milk", "1 can coconut milk"),
        ("eggs", "2 large eggs"),
    ],
)
def test_pantry_covers_the_same_product(pantry, line):
    assert ranking.pantry_covers(line, pantry)


@pytest.mark.parametrize(
    "pantry,line",
    [
        ("butter", "4 tbsp dairy free butter"),
        ("butter", "2 tbsp vegan butter"),
        ("butter", "2 tbsp peanut butter"),
        ("flour", "1 2/3 tbsp gluten free 1:1 flour"),
        ("flour", "1 cup gluten-free all-purpose flour"),
        ("flour", "1 cup cassava flour"),
        ("flour", "1/2 cup almond flour"),
        ("milk", "1 can coconut milk"),
        ("cheese", "1 cup vegan cheese"),
        ("broth", "2 cups vegetable broth"),
        ("garlic", "1 tsp garlic powder"),
        ("rice", "2 tbsp rice vinegar"),
        ("rice", "1 cup rice flour"),
    ],
)
def test_pantry_does_not_assume_a_special_version(pantry, line):
    assert not ranking.pantry_covers(line, pantry)


def test_split_by_pantry_uses_strict_matching():
    recipe = make_recipe(lines=["4 tbsp dairy free butter", "1 cup flour"])
    have, need = ranking.split_by_pantry(recipe, [PantryItem(name="butter"), PantryItem(name="flour")])
    assert [i.raw for i in have] == ["1 cup flour"]
    assert [i.raw for i in need] == ["4 tbsp dairy free butter"]
