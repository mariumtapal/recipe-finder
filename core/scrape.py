"""Turn a recipe page URL into a structured Recipe using the recipe-scrapers
library (reads the schema.org recipe data most sites embed).

Be polite: few requests, a timeout, and never republish instructions text.
"""
from urllib.parse import urlparse

import requests
from recipe_scrapers import scrape_html

from .models import Ingredient, Recipe
from .sites import is_blocked, record_scrape_result

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; RecipeAgentStudentProject/0.1)"}


def recipe_from_html(html: str, url: str) -> Recipe | None:
    """Parse already-downloaded HTML. Returns None if it isn't a usable recipe page."""
    try:
        scraper = scrape_html(html=html, org_url=url, supported_only=False)
        title = scraper.title()
        ingredients = scraper.ingredients()
    except Exception:
        return None
    if not title or not ingredients:
        return None

    def safe(fn):
        try:
            return fn()
        except Exception:
            return None

    total = safe(scraper.total_time)
    return Recipe(
        url=url,
        title=title,
        image_url=safe(scraper.image),
        total_minutes=int(total) if total else None,
        source_site=urlparse(url).netloc.removeprefix("www."),
        ingredients=[Ingredient(raw=i) for i in ingredients],
    )


def scrape_recipe(url: str, timeout: int = 15) -> Recipe | None:
    """Download and parse one URL. Returns None on any failure (blocked site,
    timeout, not a recipe...). Callers should fetch extra candidates to cover that.

    Every attempt is recorded in the saved site stats (see core/sites.py) so we
    learn which sites scrape well."""
    if is_blocked(url):
        return None
    try:
        resp = requests.get(url, headers=HEADERS, timeout=timeout)
        resp.raise_for_status()
    except requests.RequestException:
        record_scrape_result(url, worked=False)
        return None
    recipe = recipe_from_html(decoded_text(resp), url)
    record_scrape_result(url, worked=recipe is not None)
    return recipe


def decoded_text(resp: requests.Response) -> str:
    """The page text, decoded with the right character set.

    When a site's headers don't name a charset, requests falls back to
    ISO-8859-1, which garbles UTF-8 pages ('½' -> 'Â½', 'jalapeño' -> 'jalapeÃ±o').
    Garbled names can slip past pantry and allergen matching, so in that case we
    let requests detect the encoding from the page bytes instead.
    """
    if "charset" not in resp.headers.get("content-type", "").lower():
        resp.encoding = resp.apparent_encoding
    return resp.text
