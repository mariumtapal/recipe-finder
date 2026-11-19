"""Turn likes and dislikes into concrete ingredient words, using the AI.

A dislike like "spicy food" never appears in a recipe as those words: the recipe
says "2 jalapeños" or "1 tsp cayenne". So ONE batched LLM call reads the likes and
dislikes and lists the ingredient words that signal each one. The plain-code
matchers (filters.py for dislikes, ranking.py for likes) then use those words.

Why the AI is allowed here: dislikes and likes are SOFT. They only label and
re-rank recipes, never hide them. Allergies and diets are never expanded by the AI;
they stay pure code in filters.py.

Results are cached in .cache/preference_terms.json, keyed by the item's text, so
each like/dislike is only sent to the AI once. If the AI is unavailable nothing is
cached, and matching falls back to the item's own words.
"""
import json
import os
import re
from pathlib import Path

from pydantic import BaseModel, Field

from . import llm

DEFAULT_CACHE_PATH = ".cache/preference_terms.json"
MAX_WORDS_PER_ITEM = 30

# Words too general to mean anything on their own ("pepper" would flag black pepper
# for a "spicy" dislike). The AI is told to be specific; this is a safety net.
_TOO_GENERIC = {
    "pepper", "peppers", "sauce", "oil", "salt", "spice", "spices", "seasoning", "food",
    "water", "sugar substitute", "flavor", "ingredient", "ingredients", "dish", "meal",
}


class _ItemWords(BaseModel):
    number: int = 0  # the item's number in the prompt (matched by number: the AI may re-word the text)
    item: str = ""
    words: list[str] = Field(default_factory=list)
    exceptions: list[str] = Field(default_factory=list)  # e.g. "avocado oil" when it's OK


class _Expansion(BaseModel):
    items: list[_ItemWords] = Field(default_factory=list)


_PROMPT = """A recipe app matches words in ingredient lists against a person's likes and dislikes.
For EACH numbered item below (answer with its number), list the words or short phrases that would appear in a recipe's
ingredient list or title when the recipe has that quality.

- A specific food (e.g. "cilantro"): the food itself plus common other names
  (e.g. "cilantro", "coriander leaves").
- A concept (e.g. "spicy food", "sweet", "seafood", "fried"): the concrete ingredients
  or words that make a dish that way (e.g. spicy: "jalapeño", "cayenne", "sriracha",
  "chili flakes", "hot sauce", "chipotle", "habanero", "gochujang", "harissa").
- Be specific: never a word that also matches mild or unrelated foods (for spicy, NOT
  "pepper", which would match black pepper and bell pepper; use "chili pepper").
- Prefer the shortest distinctive word, since the app matches whole words: "cayenne",
  not "cayenne pepper" (a recipe may just say "1 tsp cayenne").
- If the item names an exception (e.g. "avocado, but avocado oil is ok"), NEVER list the
  exception in words, and put the exception's words in "exceptions" (e.g. "avocado oil").
  Otherwise leave "exceptions" empty.
- Skip ingredients found in almost every recipe (salt of any kind, water, cooking oil):
  they would match everything.
- Lowercase, at most {max_words} per item.

Items:
{items}"""


def _cache_path() -> Path:
    return Path(os.getenv("PREFERENCE_CACHE_PATH", DEFAULT_CACHE_PATH))


def _key(item: str) -> str:
    return " ".join(item.lower().split())


def _load() -> dict[str, dict]:
    """{item key: {"words": [...], "exceptions": [...]}} (older caches stored a plain list)."""
    try:
        raw = json.loads(_cache_path().read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return {k: (v if isinstance(v, dict) else {"words": v, "exceptions": []}) for k, v in raw.items()}


def _save(cache: dict[str, dict]) -> None:
    try:
        path = _cache_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cache, indent=2, sort_keys=True, ensure_ascii=False))
    except OSError:
        pass


# Words that, as the LAST word, mean an everyday staple ("kosher salt", "olive oil").
_STAPLE_ENDINGS = {"salt", "water", "oil"}


def _clean(words: list[str], item: str = "") -> list[str]:
    out: list[str] = []
    for w in words:
        w = " ".join(str(w).lower().split()).strip(" .,;:'\"")
        if not w or len(w) > 40 or w in _TOO_GENERIC or not re.search(r"[a-z]", w):
            continue
        if w.split()[-1] in _STAPLE_ENDINGS and w not in item.lower():
            continue  # everyday staples match nearly every recipe
        if w not in out:
            out.append(w)
    return out[:MAX_WORDS_PER_ITEM]


def cached_terms(items: list[str]) -> dict[str, list[str]]:
    """{item: words} from the cache only (no AI call). Every item matches at least its
    own text, whether or not it has been expanded yet."""
    cache = _load()
    return {
        item: _clean([_key(item)] + cache.get(_key(item), {}).get("words", []), item) or [_key(item)]
        for item in items
    }


def cached_exceptions(items: list[str]) -> dict[str, list[str]]:
    """{item: phrases that are OK even though they contain the item's words}, e.g.
    "avocado, but avocado oil is ok" -> ["avocado oil"]. Cache only, no AI call."""
    cache = _load()
    return {item: cache.get(_key(item), {}).get("exceptions", []) for item in items}


def expand(items: list[str]) -> dict[str, list[str]]:
    """Make sure every item is expanded (ONE AI call for all the new ones), then return
    {item: words}. Never raises: if the AI fails, items match their own words only."""
    cache = _load()
    new = [i for i in dict.fromkeys(items) if i.strip() and _key(i) not in cache]
    if new:
        prompt = _PROMPT.format(
            max_words=MAX_WORDS_PER_ITEM, items="\n".join(f"{n}. {i}" for n, i in enumerate(new, 1))
        )
        try:
            reply = llm.chat_json([{"role": "user", "content": prompt}], _Expansion)
        except Exception:
            reply = None
        if reply is not None:
            by_number = {x.number: x for x in reply.items if x.number}
            by_key = {_key(x.item): x for x in reply.items if x.item}
            for n, item in enumerate(new, 1):
                got = by_number.get(n) or by_key.get(_key(item))
                cache[_key(item)] = {
                    "words": _clean(got.words if got else [], item),
                    "exceptions": [" ".join(e.lower().split()) for e in (got.exceptions if got else []) if e.strip()][:10],
                }
            _save(cache)
    return cached_terms(items)
