"""The recommend() pipeline with fake search and scrape: no network, no keys."""
from core import recommend
from core.models import PantryItem, Restriction, UserProfile
from core.search import SearchError, SearchHit

from .helpers import make_recipe

PAGES = {
    "https://a.com/fast": make_recipe("Fast Salmon", 20, ["2 salmon fillets", "1 lemon"], "https://a.com/fast"),
    "https://b.com/slow": make_recipe("Slow Stew", 90, ["1 kg beef"], "https://b.com/slow"),
    "https://c.com/nuts": make_recipe("Pesto Pasta", 15, ["200 g pasta", "3 tbsp pesto"], "https://c.com/nuts"),
    "https://d.com/notime": make_recipe("Mystery Dish", None, ["1 cup rice"], "https://d.com/notime"),
    "https://e.com/garlic": make_recipe("Garlic Rice", 25, ["1 cup rice", "3 cloves garlic"], "https://e.com/garlic"),
    "https://f.com/list": None,  # e.g. a 'best recipes' list page
}


def fake_search(urls):
    calls = []

    def search_fn(query):
        calls.append(query)
        return [SearchHit(title="", url=u) for u in urls]

    return search_fn, calls


def scrape_fn(url):
    return PAGES[url]


def run(profile=None, pantry=(), max_minutes=30, n=5, search_fn=None):
    search_fn = search_fn or fake_search(list(PAGES))[0]
    return recommend.run_pipeline(
        "dinner", max_minutes, n,
        profile=profile or UserProfile(), pantry=list(pantry), favorites=[],
        search_fn=search_fn, scrape_fn=scrape_fn,
    )


def test_only_recipes_within_time_are_returned():
    result = run(max_minutes=30)
    titles = {r.title for r in result.recipes}
    assert "Slow Stew" not in titles
    assert "Mystery Dish" not in titles  # unknown time is blocked, not guessed
    assert all(r.total_minutes <= 30 for r in result.recipes)


def test_nut_allergy_blocks_hidden_nuts():
    profile = UserProfile(restrictions=[Restriction(type="allergy", value="nuts")])
    titles = {r.title for r in run(profile=profile).recipes}
    assert "Pesto Pasta" not in titles
    assert titles == {"Fast Salmon", "Garlic Rice"}


def test_pantry_ranks_recipes_you_can_make_first():
    result = run(pantry=[PantryItem(name="rice"), PantryItem(name="garlic")])
    assert result.recipes[0].title == "Garlic Rice"


def test_shortfall_explains_why():
    result = run(max_minutes=30)
    msg = result.notes[-1]
    assert msg.startswith("Found 3 of 5")
    assert "longer than 30 minutes" in msg
    assert "didn't list a cooking time" in msg
    assert "weren't readable" in msg


def test_second_search_only_when_first_is_not_enough():
    search_fn, calls = fake_search(list(PAGES))
    run(n=2, search_fn=search_fn)
    assert len(calls) == 1  # 3 recipes passed, 2 wanted: no extra credit spent

    search_fn, calls = fake_search(list(PAGES))
    run(n=5, search_fn=search_fn)
    assert len(calls) == recommend.MAX_SEARCHES


def test_same_page_from_second_search_is_not_scraped_again():
    scraped = []

    def counting_scrape(url):
        scraped.append(url)
        return PAGES[url]

    recommend.run_pipeline(
        "dinner", 30, 5, profile=UserProfile(), pantry=[], favorites=[],
        search_fn=fake_search(list(PAGES))[0], scrape_fn=counting_scrape,
    )
    assert sorted(scraped) == sorted(PAGES)  # each page once, despite 2 searches


def test_search_failure_gives_message_not_crash():
    def broken(query):
        raise SearchError("quota exceeded")

    result = run(search_fn=broken)
    assert result.recipes == []
    assert any("Web search failed" in n for n in result.notes)


def test_crashing_scraper_on_one_page_does_not_break_search():
    def flaky(url):
        if url == "https://a.com/fast":
            raise RuntimeError("boom")
        return PAGES[url]

    result = recommend.run_pipeline(
        "dinner", 30, 5, profile=UserProfile(), pantry=[], favorites=[],
        search_fn=fake_search(list(PAGES))[0], scrape_fn=flaky,
    )
    assert {r.title for r in result.recipes} == {"Pesto Pasta", "Garlic Rice"}


def test_unsupported_diet_is_surfaced():
    profile = UserProfile(restrictions=[Restriction(type="diet", value="keto")])
    assert any("keto" in n for n in run(profile=profile).notes)


def test_fake_mode_uses_sample_recipes(monkeypatch):
    monkeypatch.setenv("USE_FAKE_RECOMMEND", "1")
    assert len(recommend.recommend_with_notes("fish", 30).recipes) == 5
