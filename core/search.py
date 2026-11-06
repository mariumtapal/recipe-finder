"""Web search via Tavily (free tier: check tavily.com for current limits).

Each basic search costs 1 credit, so be thrifty: 2-3 searches per request and
cache results (see the 'caching' issue).
"""
import os

from pydantic import BaseModel


class SearchError(RuntimeError):
    pass


class SearchHit(BaseModel):
    title: str
    url: str
    snippet: str = ""


def web_search(query: str, max_results: int = 8) -> list[SearchHit]:
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        raise SearchError("TAVILY_API_KEY is not set (see .env.example)")
    from tavily import TavilyClient  # imported here so the app starts without a key

    try:
        resp = TavilyClient(api_key=api_key).search(
            query=query, search_depth="basic", max_results=max_results
        )
    except Exception as e:
        raise SearchError(f"Search failed: {e}") from e
    return [
        SearchHit(title=r.get("title", ""), url=r["url"], snippet=r.get("content", ""))
        for r in resp.get("results", [])
        if r.get("url")
    ]
