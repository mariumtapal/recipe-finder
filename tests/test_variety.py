"""Results should be different kinds of dish, not five mug cakes."""
from core import ranking, recommend
from core.models import UserProfile
from core.search import SearchHit

from .helpers import make_recipe


def r(title, url):
    return make_recipe(title, 10, ["1 egg"], url)


MUGS = [r(f"{w} Chocolate Mug Cake", f"https://m.com/{w}") for w in ("Vegan", "Fudgy", "Nutella", "Oat")]
OTHERS = [r("Chocolate Pancakes", "https://o.com/1"), r("Fudgy Brownies", "https://o.com/2")]


def test_dish_words_ignore_request_and_filler():
    assert ranking.dish_words("Easy Chocolate Mug Cake Recipe", "chocolate") == {"mug", "cake"}


def test_pick_diverse_prefers_different_kinds():
    got = ranking.pick_diverse(MUGS + OTHERS, 3, "chocolate")
    assert {x.title for x in got} >= {"Chocolate Pancakes", "Fudgy Brownies"}
    assert sum("Mug" in x.title for x in got) == 1


def test_repeats_are_capped_not_filled_to_n():
    assert len(ranking.pick_diverse(MUGS, 5, "chocolate")) == ranking.MAX_PER_KIND


def test_same_title_from_two_sites_is_shown_once():
    twins = [r("No Egg Chocolate Mug Cake", "https://a.com/1"), r("No Egg Chocolate Mug Cake", "https://b.com/1")]
    assert len(ranking.pick_diverse(twins, 5, "chocolate")) == 1


def test_pipeline_keeps_searching_when_results_are_all_alike():
    pages = {x.url: x for x in MUGS + OTHERS}
    calls = []

    def search_fn(q):
        calls.append(q)
        return [SearchHit(title="", url=x.url) for x in (MUGS if len(calls) == 1 else OTHERS)]

    res = recommend.run_pipeline(
        "chocolate", 30, 3, UserProfile(), [], [], search_fn=search_fn,
        scrape_fn=pages.get, queries=["a recipe", "b recipe", "c recipe"],
    )
    assert len(calls) == 2
    assert {"Chocolate Pancakes", "Fudgy Brownies"} <= {x.title for x in res.recipes}


def test_never_two_of_the_same_kind_of_dish():
    frittatas = [r("Salmon Frittata", "https://a.com/1"), r("Smoked Salmon Frittata", "https://b.com/2"),
                 r("Spinach Frittata", "https://c.com/3"), r("Blueberry Pancakes", "https://d.com/4")]
    got = [x.title for x in ranking.pick_diverse(frittatas, 5, "breakfast")]
    assert got == ["Salmon Frittata", "Blueberry Pancakes"]  # one frittata, then something different
