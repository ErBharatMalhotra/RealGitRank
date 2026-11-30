"""The public search layer carries an explicit state and the activity score."""
import gzip
import json

import pytest

from chunks import (
    DetailWriter,
    dedupe_rows,
    detail_prefix,
    detail_row,
    ensure_tail,
    iter_tail_rows,
    legacy_bucket,
    normalize_tail_row,
    public_row,
    search_bucket,
    search_row,
    write_legacy_shards,
)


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


def test_legacy_bucket_matches_the_old_badge_worker():
    assert legacy_bucket("ErBharat") == "e"
    assert legacy_bucket("9lives") == "9"
    assert legacy_bucket("-weird") == "other"


def test_legacy_shards_cover_only_the_listed_board(tmp_path):
    """Old Worker keeps answering for listed accounts after the gzip switch."""
    listed = [
        {"username": "alice", "rank": 1, "rank_score": 5.0},
        {"username": "bob", "rank": 2, "rank_score": 4.0},
        {"username": "-weird", "rank": 3, "rank_score": 3.0},
    ]
    keys = write_legacy_shards(listed, str(tmp_path))
    assert keys == ["a", "b", "other"]
    assert json.loads((tmp_path / "a.json").read_text(encoding="utf-8")) == [
        ["alice", 1, 5.0, "ranked", 1]
    ]
    assert json.loads((tmp_path / "other.json").read_text(encoding="utf-8"))[0][0] == "-weird"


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


def test_search_bucket_is_two_characters():
    """One-character buckets reach tens of megabytes at 21.8M rows."""
    assert search_bucket("ErBharatMalhotra") == "er"
    assert search_bucket("9lives") == "9l"
    assert search_bucket("x") == "x_"
    assert search_bucket("-weird") == "_"
    assert search_bucket("") == "_"


def test_iter_tail_rows_streams_a_compact_array(tmp_path):
    rows = [["a", 1, 2.5], ["bb", 2, 1.0], ["ccc", 3, 0.5]]
    path = tmp_path / "tail.json"
    path.write_text("[" + ",".join(json.dumps(r) for r in rows) + "]", encoding="utf-8")
    assert list(iter_tail_rows(str(path), block_size=7)) == rows


def test_iter_tail_rows_still_reads_old_object_rows(tmp_path):
    rows = [{"username": "a", "rank": 1, "rank_score": 2.5}]
    path = tmp_path / "tail.json"
    path.write_text(json.dumps(rows), encoding="utf-8")
    assert list(iter_tail_rows(str(path), block_size=5)) == rows


def test_iter_tail_rows_missing_file_is_empty(tmp_path):
    assert list(iter_tail_rows(str(tmp_path / "missing.json"))) == []


def test_normalize_tail_row_handles_both_formats():
    assert normalize_tail_row(["dev", 7, 3.0]) == {"username": "dev", "rank": 7, "rank_score": 3.0}
    assert normalize_tail_row({"username": "dev", "rank": 7, "rank_score": 3.0})["username"] == "dev"
    assert normalize_tail_row([None, 1, 2]) is None
    assert normalize_tail_row({}) is None
    assert normalize_tail_row("nope") is None


def test_normalize_tail_row_reads_the_activity_breakdown():
    row = normalize_tail_row(["dev", 7, 3.0, 10, 2, 1, 0, 5, 3, 42])
    assert row["total_pushes"] == 10
    assert row["merged_prs"] == 2
    assert row["closed_issues"] == 1
    assert row["pr_reviews"] == 0
    assert row["issue_comments"] == 5
    assert row["releases"] == 3
    assert row["active_days"] == 42
    # Older runs stop at the score; no components are invented.
    assert "total_pushes" not in normalize_tail_row(["old", 900000, 1.0])


def test_detail_prefix_pads_to_three_characters():
    assert detail_prefix("ErBharatMalhotra") == "erb"
    assert detail_prefix("9lives") == "9li"
    assert detail_prefix("x") == "x__"
    assert detail_prefix("-weird") == "_we"
    assert detail_prefix("") == "___"


def test_detail_row_is_the_public_breakdown():
    assert detail_row({
        "username": "alice", "rank": 1, "rank_score": 5.0,
        "total_pushes": 4, "merged_prs": 1, "closed_issues": 0,
        "pr_reviews": 0, "issue_comments": 0, "releases": 0, "active_days": 3,
    }) == ["alice", 1, 5.0, 4, 1, 0, 0, 0, 0, 3]


def test_main_publishes_detail_shards_and_passes_verification(tmp_path, monkeypatch):
    """The index advertises the detail layer and verify_public accepts it."""
    import chunks
    import verify_public

    monkeypatch.delenv("RGR_REQUIRE_TAIL", raising=False)
    (tmp_path / "data").mkdir()
    (tmp_path / "web" / "public" / "data").mkdir(parents=True)
    listed = [
        {
            "username": f"user{i}", "rank": i + 1, "rank_score": 100 - i,
            "total_pushes": i, "merged_prs": 1, "closed_issues": 0,
            "pr_reviews": 0, "issue_comments": 0, "releases": 0, "active_days": 5,
        }
        for i in range(3)
    ]
    (tmp_path / "data" / "leaderboard.json").write_text(json.dumps(listed), encoding="utf-8")
    tail = [[f"tail{i}", 4 + i, 50 - i, i, 1, 0, 0, 2, 0, 7] for i in range(3)]
    # An older cached tail stops at the score; it must not become a zero breakdown.
    tail.append(["oldtail", 7, 5.0])
    (tmp_path / "data" / "long_tail.json").write_text(json.dumps(tail), encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    chunks.main()

    index = json.loads(
        (tmp_path / "web" / "public" / "data" / "chunks" / "index.json").read_text(encoding="utf-8")
    )
    assert index["detail_total"] == 6
    assert index["detail_rank_limit"] == 250000
    detail_files = list((tmp_path / "web" / "public" / "data" / "search" / "detail").glob("*.json.gz"))
    assert len(detail_files) == index["detail_shards"]
    assert verify_public.check(
        "web/public/data", {"users_ranked": 6}, min_buckets=0
    ) == []


def test_detail_writer_groups_rows_into_gzip_shards(tmp_path):
    writer = DetailWriter(str(tmp_path))
    writer.add({
        "username": "alice", "rank": 1, "rank_score": 5.0,
        "total_pushes": 4, "merged_prs": 1, "closed_issues": 0,
        "pr_reviews": 0, "issue_comments": 0, "releases": 0, "active_days": 3,
    })
    writer.add({"username": "alex", "rank": 2, "rank_score": 2.0})
    keys, total = writer.close()
    assert keys == ["ale", "ali"]
    assert total == 2
    with gzip.open(tmp_path / "ali.json.gz", "rt", encoding="utf-8") as f:
        assert json.load(f) == [["alice", 1, 5.0, 4, 1, 0, 0, 0, 0, 3]]
    with gzip.open(tmp_path / "ale.json.gz", "rt", encoding="utf-8") as f:
        assert json.load(f) == [["alex", 2, 2.0, 0, 0, 0, 0, 0, 0, 0]]
