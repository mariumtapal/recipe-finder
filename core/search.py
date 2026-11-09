"""Web search via Tavily (free tier: check tavily.com for current limits).

Each basic search costs 1 credit, so be thrifty: 2-3 searches per request and
cache results (see the 'caching' issue).
"""
import os

from pydantic import BaseModel

from .sites import BLOCKED_DOMAINS, dedupe_urls


class SearchError(RuntimeError):
    pass


class SearchHit(BaseModel):
    title: str
    url: str
    snippet: str = ""


def web_search(query: str, max_results: int = 8) -> list[SearchHit]:
    """Search the web. Video/social sites are excluded and duplicate links to the
    same page are dropped, so every hit returned is worth trying to scrape."""
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        raise SearchError("TAVILY_API_KEY is not set (see .env.example)")
    from tavily import TavilyClient  # imported here so the app starts without a key

    try:
        resp = TavilyClient(api_key=api_key).search(
            query=query,
            search_depth="basic",
            max_results=max_results,
            exclude_domains=list(BLOCKED_DOMAINS),  # don't waste result slots on them
        )
    except Exception as e:
        raise SearchError(f"Search failed: {e}") from e
    return hits_from_response(resp)


def hits_from_response(resp: dict) -> list[SearchHit]:
    """Turn Tavily's reply into hits, dropping blocked sites and duplicate pages.
    (Blocked sites are filtered here too, in case Tavily still returns one.)"""
    by_url = {r["url"]: r for r in resp.get("results", []) if r.get("url")}
    return [
        SearchHit(title=by_url[u].get("title", ""), url=u, snippet=by_url[u].get("content", ""))
        for u in dedupe_urls(list(by_url))
    ]
