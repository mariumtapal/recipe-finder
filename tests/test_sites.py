"""Blocked sites, duplicate-page detection and saved site stats. No network needed."""
import pytest
import requests

from core import scrape, sites
from core.search import hits_from_response

from .test_scrape import SAMPLE


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=_ACyOCZFGcs",
        "https://youtu.be/abc",
        "https://m.youtube.com/watch?v=x",
        "https://www.instagram.com/p/xyz/",
        "https://www.tiktok.com/@chef/video/1",
        "https://uk.pinterest.com/pin/123/",
        "https://www.facebook.com/somepage/posts/1",
    ],
)
def test_blocked_sites_are_blocked(url):
    assert sites.is_blocked(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://www.recipetineats.com/lemon-garlic-salmon",
        "https://notyoutube.com/recipe",  # only real youtube.com subdomains count
    ],
)
def test_normal_sites_are_not_blocked(url):
    assert not sites.is_blocked(url)


def test_comment_links_to_same_post_are_one_page():
    urls = [
        "https://thebigmansworld.com?p=60122#comment-339234",
        "https://thebigmansworld.com?p=60122#comment-325922",
        "https://thebigmansworld.com/?p=60122#comment-356923",
    ]
    assert sites.dedupe_urls(urls) == [urls[0]]


def test_tracking_params_www_and_trailing_slash_dont_make_a_new_page():
    urls = [
        "https://www.example.com/garlic-pasta/",
        "https://example.com/garlic-pasta?utm_source=x",
        "https://EXAMPLE.com/garlic-pasta",
    ]
    assert sites.dedupe_urls(urls) == [urls[0]]


def test_different_pages_on_same_site_are_kept():
    urls = ["https://thebigmansworld.com?p=1", "https://thebigmansworld.com?p=2"]
    assert sites.dedupe_urls(urls) == urls


def test_search_hits_drop_blocked_and_duplicates():
    resp = {
        "results": [
            {"url": "https://www.youtube.com/watch?v=1", "title": "video"},
            {"url": "https://a.com/soup#comment-1", "title": "Soup"},
            {"url": "https://a.com/soup#comment-2", "title": "Soup again"},
            {"url": "https://b.com/stew", "title": "Stew"},
            {"title": "no url"},
        ]
    }
    hits = hits_from_response(resp)
    assert [h.url for h in hits] == ["https://a.com/soup#comment-1", "https://b.com/stew"]


def test_stats_are_saved_and_counted():
    sites.record_scrape_result("https://www.good.com/a", worked=True)
    sites.record_scrape_result("https://good.com/b", worked=True)
    sites.record_scrape_result("https://bad.com/list", worked=False)
    stats = sites.load_site_stats()
    assert stats["good.com"]["worked"] == 2
    assert stats["bad.com"] == {"worked": 0, "failed": 1, "last_seen": stats["bad.com"]["last_seen"]}
    assert sites.working_sites() == ["good.com"]


def _fake_response(text: str, content_type: str = "text/html; charset=utf-8") -> requests.Response:
    """A real requests.Response built in memory, so decoding behaves like the real thing."""
    resp = requests.Response()
    resp.status_code = 200
    resp._content = text.encode("utf-8")
    resp.headers["content-type"] = content_type
    resp.encoding = requests.utils.get_encoding_from_headers(resp.headers)
    return resp


@pytest.mark.parametrize("content_type", ["text/html", "text/html; charset=utf-8"])
def test_utf8_page_decodes_correctly_with_or_without_charset_header(content_type):
    page = "<html><body>" + "½ tsp sesame oil, 1 jalapeño, crème fraîche. " * 20 + "</body></html>"
    text = scrape.decoded_text(_fake_response(page, content_type))
    assert "½ tsp" in text and "jalapeño" in text and "crème fraîche" in text
    assert "Â" not in text and "Ã" not in text


def test_scrape_recipe_records_success_and_failure(monkeypatch):
    pages = {"https://ok.com/r": SAMPLE, "https://nope.com/r": "<html>no recipe</html>"}
    monkeypatch.setattr(scrape.requests, "get", lambda url, **kw: _fake_response(pages[url]))
    assert scrape.scrape_recipe("https://ok.com/r") is not None
    assert scrape.scrape_recipe("https://nope.com/r") is None
    stats = sites.load_site_stats()
    assert stats["ok.com"]["worked"] == 1
    assert stats["nope.com"]["failed"] == 1


def test_scrape_recipe_never_downloads_blocked_sites(monkeypatch):
    def boom(*a, **kw):
        raise AssertionError("should not download blocked sites")

    monkeypatch.setattr(scrape.requests, "get", boom)
    assert scrape.scrape_recipe("https://www.youtube.com/watch?v=1") is None
    assert sites.load_site_stats() == {}


def test_network_error_counts_as_failure(monkeypatch):
    def fail(*a, **kw):
        raise requests.ConnectionError("down")

    monkeypatch.setattr(scrape.requests, "get", fail)
    assert scrape.scrape_recipe("https://flaky.com/r") is None
    assert sites.load_site_stats()["flaky.com"]["failed"] == 1
