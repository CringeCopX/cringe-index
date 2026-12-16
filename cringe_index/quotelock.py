"""Quote-lock: a record only counts if its evidence quote appears word for word in the source item.

Code makes the final accept or reject decision. The model never does.
Allowed differences: runs of whitespace and curly versus straight quotes. Nothing else:
capital letters, punctuation and word order must match.
"""
from __future__ import annotations

import re

from .schema import QUOTE_MAX_CHARS, QUOTE_MAX_WORDS, QUOTE_MIN_CHARS

_QUOTE_MAP = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'", "\u2032": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u201f": '"', "\u2033": '"',
    "\u00a0": " ",
})


def normalize(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").translate(_QUOTE_MAP)).strip()


def check(quote: str, brand: str, title: str, summary: str):
    """Return (ok, reason, field). field is "title" or "summary" when ok. Reason is a short code when not ok."""
    q = normalize(quote)
    if not q:
        return False, "quote_empty", ""
    if len(q) < QUOTE_MIN_CHARS:
        return False, "quote_too_short", ""
    if len(q) > QUOTE_MAX_CHARS:
        return False, "quote_too_long", ""
    if len(q.split()) > QUOTE_MAX_WORDS:
        return False, "quote_too_many_words", ""
    fields = (("title", normalize(title)), ("summary", normalize(summary)))
    found = next((name for name, text in fields if q in text), "")
    if not found:
        return False, "quote_not_in_item", ""
    b = normalize(brand).casefold()
    if not b or not any(b in text.casefold() for _, text in fields):
        return False, "brand_not_in_item", ""
    return True, "", found
