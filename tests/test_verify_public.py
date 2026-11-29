"""The publish gate must catch a truncated or inconsistent public data layer."""
import json
import os

from verify_public import check


def write_public(tmp_path, total=1200, listed=1000, pages=4, buckets=None, digest="abc"):
    data = tmp_path
    chunks = data / "chunks"
    search = data / "search"
    chunks.mkdir(parents=True)
    search.mkdir(parents=True)
    buckets = buckets if buckets is not None else ["al", "bo", "er"]
    for page in range(1, pages + 1):
        (chunks / f"page_{page}.json").write_text("[]", encoding="utf-8")
    for key in buckets:
        (search / f"{key}.json.gz").write_bytes(b"")
    (search / "names.json").write_text("[]", encoding="utf-8")
    index = {
        "total": total,
        "listed": listed,
        "pages": pages,
        "buckets": buckets,
        "snapshot_sha256": digest,
    }
    (chunks / "index.json").write_text(json.dumps(index), encoding="utf-8")


def test_consistent_layer_passes(tmp_path):
    write_public(tmp_path)
    assert check(str(tmp_path), {"users_ranked": 1200}, chunk_size=250, min_buckets=3) == []


def test_missing_index_fails(tmp_path):
    assert check(str(tmp_path), None) != []


def test_shrunken_board_against_status_fails(tmp_path):
    write_public(tmp_path, total=1000, listed=1000, pages=4)
    errors = check(str(tmp_path), {"users_ranked": 21_880_707}, chunk_size=250, min_buckets=3)
    assert any("status.json reports" in e for e in errors)


def test_wrong_page_count_fails(tmp_path):
    write_public(tmp_path, pages=3)
    errors = check(str(tmp_path), None, chunk_size=250, min_buckets=3)
    assert any("index.pages" in e for e in errors)


def test_missing_shard_fails(tmp_path):
    write_public(tmp_path, buckets=["al"])
    os.remove(tmp_path / "search" / "al.json.gz")
    errors = check(str(tmp_path), None, chunk_size=250, min_buckets=3)
    assert any("search shards" in e for e in errors)
    assert any("al.json.gz" in e for e in errors)


def test_missing_digest_fails(tmp_path):
    write_public(tmp_path, digest="")
    assert any("snapshot_sha256" in e for e in check(str(tmp_path), None, chunk_size=250, min_buckets=3))
