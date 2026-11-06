"""Tiny shared helper for matching ingredient words in free text."""
import re


def contains_term(text: str, term: str) -> bool:
    """True if `term` appears in `text` as a whole word (optionally plural).

    "peanut" matches "2 tbsp peanut butter" and "peanuts", but "egg" does NOT
    match "eggplant" and "nut" does NOT match "nutmeg".
    """
    term = term.strip().lower()
    if not term:
        return False
    pattern = rf"(?<![a-z]){re.escape(term)}(?:e?s)?(?![a-z])"
    return re.search(pattern, text.lower()) is not None
