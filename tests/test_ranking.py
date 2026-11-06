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
