"""Try the search + scrape steps from the command line (no UI, no LLM needed).

    python scripts/try_search.py "30 minute salmon dinner"

Needs TAVILY_API_KEY in .env. Prints up to 5 parsed recipes so you can see what the
real internet gives you before building on top of it.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.scrape import scrape_recipe  # noqa: E402
from core.search import SearchError, web_search  # noqa: E402
from core.sites import load_site_stats  # noqa: E402


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit('usage: python scripts/try_search.py "your query"')
    query = " ".join(sys.argv[1:])
    try:
        hits = web_search(f"{query} recipe", max_results=12)
    except SearchError as e:
        sys.exit(str(e))
    print(
        f"{len(hits)} search hits (video/social sites and duplicate pages already removed). "
        "Scraping until we have 5 recipes...\n"
    )

    found = 0
    for hit in hits:
        recipe = scrape_recipe(hit.url)
        if recipe is None:
            print(f"  skipped (couldn't parse): {hit.url}")
            continue
        found += 1
        print(f"{found}. {recipe.title}  [{recipe.total_minutes or '?'} min]  {recipe.url}")
        for ing in recipe.ingredients[:5]:
            print(f"     - {ing.raw}")
        if len(recipe.ingredients) > 5:
            print(f"     ... and {len(recipe.ingredients) - 5} more")
        if found == 5:
            break

    print_site_stats()


def print_site_stats() -> None:
    """Show the running record of which sites scrape well (saved across runs)."""
    stats = load_site_stats()
    if not stats:
        return
    print("\nSites so far (saved in .cache/site_stats.json):")
    ranked = sorted(stats.items(), key=lambda kv: (-kv[1]["worked"], kv[1]["failed"]))
    for domain, s in ranked:
        print(f"  {domain:35} worked {s['worked']:>2}  failed {s['failed']:>2}")


if __name__ == "__main__":
    main()
