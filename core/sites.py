"""Which recipe sites to skip, how to spot duplicate links, and a saved record of
which sites scrape well.

Why this exists: in early tests most search hits were wasted on videos/social
media (no recipe data to read) and on the same blog post linked several times
via '#comment-123' anchors. Filtering those out before scraping saves time and
leaves room for real recipes, without spending extra search credits.
"""
import json
import os
import threading
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

# Sites that never have scrapeable recipe data. Always skipped, and also sent to
# Tavily as exclude_domains so they don't use up search result slots.
BLOCKED_DOMAINS: tuple[str, ...] = (
    "youtube.com",
    "youtu.be",
    "instagram.com",
    "tiktok.com",
    "pinterest.com",
    "facebook.com",
)

# Query parameters that only track clicks; two links differing only in these are the same page.
_TRACKING_PARAMS = ("utm_", "fbclid", "gclid", "mc_cid", "mc_eid")

DEFAULT_STATS_PATH = ".cache/site_stats.json"

# Pages are scraped in parallel threads; without this, two threads could write
# the stats file at once and lose counts.
_stats_lock = threading.Lock()


def domain_of(url: str) -> str:
    """'https://www.Example.com/x' -> 'example.com'."""
    return urlparse(url).netloc.lower().removeprefix("www.")


def is_blocked(url: str) -> bool:
    """True for blocked sites and their subdomains (m.youtube.com, uk.pinterest.com...)."""
    host = domain_of(url)
    return any(host == d or host.endswith("." + d) for d in BLOCKED_DOMAINS)


def normalize_url(url: str) -> str:
    """A canonical form so the same page is recognised however it was linked.

    Drops '#fragments' (e.g. '#comment-339234'), tracking parameters and a
    trailing slash, and lowercases the host. Other query parameters are kept,
    because some sites use them to pick the page ('?p=60122').
    """
    parts = urlparse(url.strip())
    query = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith(_TRACKING_PARAMS)
    ]
    path = parts.path.rstrip("/") or "/"
    return urlunparse(
        (parts.scheme.lower(), domain_of(url), path, "", urlencode(query), "")
    )


def dedupe_urls(urls: list[str]) -> list[str]:
    """Keep the first link to each page, in order, and drop blocked sites."""
    seen: set[str] = set()
    out: list[str] = []
    for url in urls:
        key = normalize_url(url)
        if key in seen or is_blocked(url):
            continue
        seen.add(key)
        out.append(url)
    return out


# ------------------------------------------------------------ saved site stats
def _stats_path() -> Path:
    return Path(os.getenv("SITE_STATS_PATH", DEFAULT_STATS_PATH))


def load_site_stats() -> dict[str, dict]:
    """{domain: {"worked": n, "failed": n, "last_seen": "YYYY-MM-DD"}}. Empty if none saved yet."""
    try:
        return json.loads(_stats_path().read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def record_scrape_result(url: str, worked: bool) -> None:
    """Remember whether scraping a page on this site worked.

    A failure is only a hint: a site's list pages fail even when its single
    recipes scrape fine, so look at both counts rather than skipping on failure.
    Never raises; losing a stat is better than breaking a search.
    """
    with _stats_lock:
        try:
            stats = load_site_stats()
            entry = stats.setdefault(domain_of(url), {"worked": 0, "failed": 0})
            entry["worked" if worked else "failed"] += 1
            entry["last_seen"] = date.today().isoformat()
            path = _stats_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(stats, indent=2, sort_keys=True))
        except OSError:
            pass


def working_sites(min_worked: int = 1) -> list[str]:
    """Domains that have produced at least `min_worked` recipes, best first."""
    stats = load_site_stats()
    good = [d for d, s in stats.items() if s.get("worked", 0) >= min_worked]
    return sorted(good, key=lambda d: (-stats[d]["worked"], stats[d].get("failed", 0)))
