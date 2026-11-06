"""Scraper test using local HTML, so it needs no network."""
import json

from core.scrape import recipe_from_html

SAMPLE = """<html><head><title>Test</title>
<script type="application/ld+json">%s</script></head><body></body></html>""" % json.dumps(
    {
        "@context": "https://schema.org",
        "@type": "Recipe",
        "name": "Garlic Pasta",
        "totalTime": "PT25M",
        "recipeIngredient": ["200 g spaghetti", "3 cloves garlic", "2 tbsp olive oil"],
        "recipeInstructions": [{"@type": "HowToStep", "text": "Boil pasta."}],
    }
)


def test_parses_schema_org_recipe():
    r = recipe_from_html(SAMPLE, "https://www.example.com/garlic-pasta")
    assert r is not None
    assert r.title == "Garlic Pasta"
    assert r.total_minutes == 25
    assert r.source_site == "example.com"
    assert [i.raw for i in r.ingredients] == ["200 g spaghetti", "3 cloves garlic", "2 tbsp olive oil"]


def test_non_recipe_page_returns_none():
    assert recipe_from_html("<html><body>hello</body></html>", "https://example.com") is None
