"""The public search layer carries an explicit state and the activity score."""
import pytest

from chunks import dedupe_rows, ensure_tail, public_row, search_row


def test_dedupe_keeps_best_rank():
    rows = [
        {"username": "lx223", "rank": 33973, "rank_score": 0},
        {"username": "Other", "rank": 40000, "rank_score": 1},
        {"username": "LX223", "rank": 50001, "rank_score": 0},
    ]
    out = dedupe_rows(rows)
    assert [r["username"] for r in out] == ["lx223", "Other"]
    assert out[0]["rank"] == 33973


def test_search_row_carries_ranked_state():
    assert search_row({"username": "dev", "rank": 12, "rank_score": 412.4}, 1) == [
        "dev", 12, 412.4, "ranked", 1,
    ]


def test_search_row_never_publishes_a_listed_state():
    """An account with no activity is not published at all under score v3."""
    assert search_row({"username": "dev", "rank": 800000, "rank_score": 1}, 3200) == [
        "dev", 800000, 1.0, "ranked", 3200,
    ]


def test_public_row_adds_follower_tier_only_when_known():
    assert public_row({"username": "a", "followers": 0})["follower_tier"] == "0"
    assert public_row({"username": "b", "followers": 120})["follower_tier"] == "100-199"
    assert "follower_tier" not in public_row({"username": "c"})


def test_ensure_tail_guards_against_a_shrunken_board(monkeypatch):
    """A site rebuild without the gitignored tail must fail, not publish 50k."""
    monkeypatch.delenv("RGR_REQUIRE_TAIL", raising=False)
    ensure_tail(0)  # allowed when the caller does not require the tail
    monkeypatch.setenv("RGR_REQUIRE_TAIL", "1")
    ensure_tail(120000)
    with pytest.raises(SystemExit):
        ensure_tail(0)


def test_public_row_strips_classification_fields():
    out = public_row({"username": "d", "is_bot_classified": True, "bot_penalty": 1})
    assert "is_bot_classified" not in out and "bot_penalty" not in out
