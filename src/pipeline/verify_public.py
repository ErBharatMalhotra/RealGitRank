"""Fail before upload when the public data layer is internally inconsistent.

The site job only deploys what `chunks.py` writes. A truncated write, a missing
search layer, or a tail that silently vanished would otherwise publish a site
that looks fine on the homepage but cannot answer lookups. These checks are
cheap and run after the chunks step, in both the full and the site-only job.
"""
import gzip
import json
import math
import os
import sys

PUBLIC_DATA = "web/public/data"
CHUNK_SIZE = 250
MIN_BUCKETS = 100


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def check(public_data=PUBLIC_DATA, status=None, chunk_size=CHUNK_SIZE, min_buckets=MIN_BUCKETS):
    """Return a list of human-readable problems (empty means publishable)."""
    errors = []
    chunks_dir = os.path.join(public_data, "chunks")
    search_dir = os.path.join(public_data, "search")
    index = _load(os.path.join(chunks_dir, "index.json"), None)
    if not isinstance(index, dict):
        return [f"missing or unreadable {chunks_dir}/index.json"]

    total = int(index.get("total") or 0)
    listed = int(index.get("listed") or index.get("detailed") or 0)
    pages = int(index.get("pages") or 0)
    buckets = index.get("buckets") or []

    if total <= 0:
        errors.append("board is empty (index.total = 0)")
    if listed > total:
        errors.append(f"listed ({listed}) is larger than the whole board ({total})")
    expected_pages = math.ceil(listed / chunk_size) if listed else 0
    if pages != expected_pages:
        errors.append(f"index.pages is {pages}, expected {expected_pages} for {listed} listed rows")
    if pages and not os.path.exists(os.path.join(chunks_dir, f"page_{pages}.json")):
        errors.append(f"last page chunk page_{pages}.json is missing")
    if not index.get("snapshot_sha256"):
        errors.append("index.snapshot_sha256 is missing")

    if len(buckets) < min_buckets:
        errors.append(f"only {len(buckets)} search shards; expected at least {min_buckets}")
    for key in list(buckets)[:5]:
        if not os.path.exists(os.path.join(search_dir, f"{key}.json.gz")):
            errors.append(f"search shard {key}.json.gz is missing")
            break
    if not os.path.exists(os.path.join(search_dir, "names.json")):
        errors.append("search/names.json is missing")

    # The detail layer is optional for a fixture built by hand, but when the
    # index advertises rows it must actually be complete and readable: a
    # truncated shard would silently empty a profile's breakdown.
    detail_total = int(index.get("detail_total") or 0)
    detail_shards = int(index.get("detail_shards") or 0)
    if detail_total > 0:
        detail_dir = os.path.join(search_dir, "detail")
        if not os.path.isdir(detail_dir):
            errors.append("search/detail is missing but index.detail_total > 0")
        else:
            names = sorted(n for n in os.listdir(detail_dir) if n.endswith(".json.gz"))
            if len(names) != detail_shards:
                errors.append(
                    f"search/detail holds {len(names)} shards but index.detail_shards is {detail_shards}"
                )
            if names:
                try:
                    with gzip.open(os.path.join(detail_dir, names[0]), "rt", encoding="utf-8") as f:
                        rows = json.load(f)
                except (OSError, ValueError):
                    errors.append(f"detail shard {names[0]} is unreadable")
                else:
                    if not isinstance(rows, list) or not rows:
                        errors.append(f"detail shard {names[0]} is not a non-empty array")

    # The search layer and the status file must describe the same board. Dedupe
    # can remove a handful of rows, so a small tolerance is allowed; a 50k board
    # against a 21.8M status is a failure.
    if status:
        status_total = int(status.get("users_ranked") or status.get("users_total") or 0)
        if status_total and abs(total - status_total) > max(50, status_total * 0.001):
            errors.append(
                f"published board has {total} accounts but status.json reports {status_total}"
            )
    return errors


def main():
    status = _load("data/status.json", {})
    errors = check(PUBLIC_DATA, status)
    if errors:
        print("Public data verification failed:", flush=True)
        for error in errors:
            print(f"  - {error}", flush=True)
        return 1
    index = _load(os.path.join(PUBLIC_DATA, "chunks", "index.json"), {})
    print(
        f"Public data verified: {index.get('total'):,} ranked, "
        f"{index.get('listed'):,} listed, {len(index.get('buckets') or [])} shards, "
        f"digest {str(index.get('snapshot_sha256'))[:12]}…",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
