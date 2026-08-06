"""Tests for app.core.search.loose_ilike's compiled SQL shape.

Compiled-SQL inspection, not execution against a real database — see
tests/test_matching.py::test_find_matches_city_filter_is_substring_not_exact_match
and tests/test_jobs.py's equivalent for the version of this check that goes
through the actual find_matches/list_jobs call sites.
"""

from __future__ import annotations

from sqlalchemy import Column, MetaData, String, Table
from sqlalchemy.dialects import postgresql

from app.core.search import loose_contains, loose_ilike

_metadata = MetaData()
_table = Table("t", _metadata, Column("city", String))


def _compiled(search_term: str) -> str:
    expr = loose_ilike(_table.c.city, search_term)
    return str(expr.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


def test_short_search_term_is_wrapped_in_wildcards():
    # e.g. searching "Lahore" against a stored "Lahore, Punjab, Pakistan"
    assert "%Lahore%" in _compiled("Lahore")


def test_search_term_longer_than_stored_value_is_still_checked_the_other_way():
    # e.g. a tool-calling model saying "Lahore, Pakistan" against a plainly
    # stored "Lahore" — wrapping only the search term in wildcards can never
    # match this direction, so the column must be wrapped instead.
    compiled = _compiled("Lahore, Pakistan")
    assert "concat" in compiled.lower()
    assert "Lahore, Pakistan" in compiled


def test_whitespace_is_stripped_before_matching():
    compiled = _compiled("  Lahore  ")
    assert "%Lahore%" in compiled
    assert "  Lahore  " not in compiled


# ---------------------------------------------------------------------------
# loose_contains — the pure-Python counterpart used by _score_location
# ---------------------------------------------------------------------------


def test_loose_contains_matches_either_direction():
    assert loose_contains("Lahore", "Lahore, Punjab, Pakistan")
    assert loose_contains("Lahore, Pakistan", "Lahore")


def test_loose_contains_is_case_and_whitespace_insensitive():
    assert loose_contains("  LAHORE  ", "lahore")


def test_loose_contains_rejects_a_genuine_mismatch():
    assert not loose_contains("Lahore", "Karachi")


def test_loose_contains_rejects_none_or_empty():
    assert not loose_contains(None, "Lahore")
    assert not loose_contains("Lahore", None)
    assert not loose_contains("", "Lahore")
    assert not loose_contains("   ", "Lahore")
