"""Small text-matching helpers shared by search/filter endpoints."""

from __future__ import annotations

from sqlalchemy import ColumnElement, func, literal, or_

# Words worth stripping off the end of a city string before comparing it —
# covers the embellishments actually seen from a tool-calling model
# ("Lahore, Pakistan", "Lahore City") without attempting a full gazetteer.
_CITY_TRAILING_WORDS = {
    "city", "pakistan", "punjab", "sindh", "balochistan", "kpk",
    "province", "district", "division", "tehsil", "region", "area",
}


def normalize_city(raw: str) -> str:
    """
    Reduce a possibly-embellished city string down to the bare city name.

    Substring matching was tried first for the city filter and rejected:
    Pakistani city names constantly share components ("kot", "abad", "pur"
    are all common), so a bidirectional substring match on "Kot" would hit
    Sialkot, Kotri, and Kot Addu — three unrelated places — and "Mian"
    would hit both Mianwali and Mian Channu. Normalizing down to the bare
    name and comparing *exactly* avoids that collision risk, while still
    handling the embellishments actually observed: a trailing ", Pakistan"
    / ", Punjab" and a trailing "City".
    """
    value = raw.strip().split(",")[0].strip()  # drop everything after the first comma
    words = value.split()
    while words and words[-1].lower() in _CITY_TRAILING_WORDS:
        words.pop()
    return " ".join(words).strip()


def city_ilike(column: ColumnElement[str], raw_city: str) -> ColumnElement[bool]:
    """Case-insensitive EXACT match on the normalized city name. Not a
    substring match — see normalize_city's docstring for why."""
    return column.ilike(normalize_city(raw_city))


def city_matches(a: str | None, b: str | None) -> bool:
    """Pure-Python counterpart to city_ilike, for comparing two already-
    loaded city strings (e.g. matching.py's _score_location comparing a
    worker's city against a job's)."""
    if not a or not b:
        return False
    a_norm, b_norm = normalize_city(a), normalize_city(b)
    return bool(a_norm) and a_norm.lower() == b_norm.lower()


def loose_ilike(column: ColumnElement[str], search_term: str) -> ColumnElement[bool]:
    """
    Case-insensitive, bidirectional substring match for free-text fields
    (e.g. job category) that don't carry the name-collision risk city
    names do — a search for "guard" matching a posted category of
    "security guard" is a feature, not a bug, the way "Kot" matching
    Sialkot would be for a city. NOT used for city names — see
    city_ilike / city_matches for those.
    """
    normalized = search_term.strip()
    return or_(
        column.ilike(f"%{normalized}%"),
        literal(normalized).ilike(func.concat("%", column, "%")),
    )
