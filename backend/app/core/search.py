"""Small text-matching helpers shared by search/filter endpoints."""

from __future__ import annotations

from sqlalchemy import ColumnElement, func, literal, or_


def loose_ilike(column: ColumnElement[str], search_term: str) -> ColumnElement[bool]:
    """
    Case-insensitive match that's forgiving in both directions:

    - `search_term` is a substring of the column's value, e.g. searching
      "Lahore" against a stored "Lahore, Punjab" — the common case.
    - The column's value is a substring of `search_term`, e.g. a
      tool-calling model saying "Lahore, Pakistan" or "Lahore City"
      against a plainly-stored "Lahore" — the case a one-directional
      ilike("%term%") misses, since the stored value here is the shorter
      string and no amount of wildcarding the search term reaches it.

    A plain ilike() alone silently returns zero rows whenever the search
    term carries extra words the stored value doesn't have — this is what
    actually happened live: the chatbot's search_jobs call came back empty
    despite matching listings existing in the same city.
    """
    normalized = search_term.strip()
    return or_(
        column.ilike(f"%{normalized}%"),
        literal(normalized).ilike(func.concat("%", column, "%")),
    )


def loose_contains(a: str | None, b: str | None) -> bool:
    """
    Pure-Python counterpart to loose_ilike, for comparing two already-loaded
    strings (e.g. two city names) rather than a SQL column against a search
    term. Same bidirectional reasoning: "Lahore" and "Lahore, Pakistan"
    should be considered the same place regardless of which one happens to
    be the longer string.
    """
    if not a or not b:
        return False
    a_norm, b_norm = a.strip().lower(), b.strip().lower()
    if not a_norm or not b_norm:
        return False
    return a_norm in b_norm or b_norm in a_norm
