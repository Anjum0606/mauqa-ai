"""Tests for app.core.search's compiled SQL shape / pure-Python matching.

Compiled-SQL inspection, not execution against a real database — see
tests/test_matching.py::test_find_matches_city_filter_normalizes_before_exact_match
and tests/test_jobs.py's equivalent for the version of these checks that go
through the actual find_matches/list_jobs call sites.
"""

from __future__ import annotations

from sqlalchemy import Column, MetaData, String, Table
from sqlalchemy.dialects import postgresql

from app.core.search import city_ilike, city_matches, loose_ilike, normalize_city

_metadata = MetaData()
_table = Table("t", _metadata, Column("city", String))


def _compiled(expr) -> str:
    return str(expr.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


# ---------------------------------------------------------------------------
# normalize_city
# ---------------------------------------------------------------------------


def test_normalize_city_drops_everything_after_a_comma():
    assert normalize_city("Lahore, Pakistan") == "Lahore"
    assert normalize_city("Lahore, Punjab, Pakistan") == "Lahore"


def test_normalize_city_drops_trailing_filler_words():
    assert normalize_city("Lahore City") == "Lahore"
    assert normalize_city("Lahore District") == "Lahore"


def test_normalize_city_strips_whitespace():
    assert normalize_city("  Lahore  ") == "Lahore"


def test_normalize_city_leaves_a_plain_name_alone():
    assert normalize_city("Lahore") == "Lahore"
    # Not stripped as a "trailing word" false positive — "Kot Addu" is a
    # real, distinct city, not "Kot" plus filler.
    assert normalize_city("Kot Addu") == "Kot Addu"


# ---------------------------------------------------------------------------
# city_ilike — normalized, EXACT match (not substring)
# ---------------------------------------------------------------------------


def test_city_ilike_matches_after_normalizing_embellishment():
    compiled = _compiled(city_ilike(_table.c.city, "Lahore, Pakistan"))
    assert "'Lahore'" in compiled
    assert "%" not in compiled  # exact match, no wildcards


def test_city_ilike_does_not_wrap_in_wildcards_for_a_short_fragment():
    """Regression test for the false-positive this replaced: a plain
    substring match on "Kot" would hit Sialkot, Kotri, and Kot Addu —
    three unrelated cities. city_ilike must compile to an exact match."""
    compiled = _compiled(city_ilike(_table.c.city, "Kot"))
    assert "'Kot'" in compiled
    assert "%" not in compiled


# ---------------------------------------------------------------------------
# city_matches — pure-Python counterpart
# ---------------------------------------------------------------------------


def test_city_matches_true_for_the_same_city_however_embellished():
    assert city_matches("Lahore, Pakistan", "Lahore")
    assert city_matches("Lahore City", "Lahore")
    assert city_matches("  LAHORE  ", "lahore")


def test_city_matches_rejects_short_fragment_false_positives():
    """The exact scenario raised: "Kot" must not match Sialkot or Kotri,
    and "Mian" must not match Mianwali or Mian Channu — all real, distinct
    Pakistani cities that happen to share a substring."""
    assert not city_matches("Kot", "Sialkot")
    assert not city_matches("Kot", "Kotri")
    assert not city_matches("Mian", "Mianwali")
    assert not city_matches("Mian", "Mian Channu")


def test_city_matches_rejects_a_genuine_mismatch():
    assert not city_matches("Lahore", "Karachi")


def test_city_matches_rejects_none_or_empty():
    assert not city_matches(None, "Lahore")
    assert not city_matches("Lahore", None)
    assert not city_matches("", "Lahore")
    assert not city_matches("   ", "Lahore")


# ---------------------------------------------------------------------------
# loose_ilike — bidirectional substring, used for free-text fields (job
# category) that don't carry the city name-collision risk
# ---------------------------------------------------------------------------


def test_loose_ilike_short_search_term_is_wrapped_in_wildcards():
    compiled = _compiled(loose_ilike(_table.c.city, "driver"))
    assert "%driver%" in compiled


def test_loose_ilike_search_term_longer_than_stored_value_is_checked_the_other_way():
    compiled = _compiled(loose_ilike(_table.c.city, "driver jobs"))
    assert "concat" in compiled.lower()
    assert "driver jobs" in compiled


def test_loose_ilike_strips_whitespace():
    compiled = _compiled(loose_ilike(_table.c.city, "  driver  "))
    assert "%driver%" in compiled
    assert "  driver  " not in compiled
