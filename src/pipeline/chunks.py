"""Split the ranked list into public pages and prefix-sharded search data.

Everything under ``web/public/data`` is published on GitHub Pages, so internal
scoring signals (per-account automation classification and penalties) must never
reach that layer. The pipeline keeps them in ``data/leaderboard.json``; this
module strips them from the copies the browser can download.

Three public layers are written here:

* ``chunks/page_<n>.json`` — the *listed* board: every detailed row (top 50,000)
  in pages of 250. The long tail is **not** published page by page: at 21.8M
  rows that is ~1.8 GB and would break the 1 GB Pages limit.
* ``search/<two chars>.json.gz`` — a gzip-compressed prefix index
  ``[username, rank, score, state, page]`` covering *every* ranked account.
  Bucket keys are the first two lower-case alphanumerics (``ab`` … ``99``, plus
  ``a_`` for one-letter names and ``_`` for anything else), so each shard stays
  small instead of the tens of megabytes a one-character bucket reaches at this
  population. Gzip matters: 21.8M rows are ~940 MB as plain JSON, and GitHub
  Pages rejects a site over 1 GB. Browsers decompress with
  ``DecompressionStream``; the badge Worker does the same. ``page`` is the listed
  page pointer, and 0 for a tail row (it has no page of its own). The tail is
  streamed from disk, so the process never holds 21.8M rows in memory.
* ``search/names.json`` — ``[username, rank]`` for the listed board so a
  substring search ("bharat" finding "ErBharatMalhotra") can reach every listed
  user, not just the rows the table has already loaded.
* ``search/detail/<three chars>.json.gz`` — the activity breakdown for the top
  250,000 ranked accounts (the listed board plus the upper half of the tail):
  ``[username, rank, score, pushes, merged_prs, closed_issues, reviews,
  comments, releases, active_days]``. A profile page can show *how* a score was
  built for every account a visitor is likely to look up, not only the top
  50,000. Three-character prefixes keep each shard small; the whole layer is
  built in memory (~250k short rows) and written one file at a time, because
  ~28,000 open gzip handles would exhaust the process limit.
"""
import gzip
import hashlib
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from static_api import follower_tier

CHUNK_SIZE = 250
PUBLIC_DATA = "web/public/data"
LONG_TAIL_PATH = "data/long_tail.json"
SEARCH_SCHEMA = 5
BUCKET_LENGTH = 2
DETAIL_PREFIX_LENGTH = 3
DETAIL_RANK_LIMIT = 250000
# Order matches run.py's tail row: score, then these seven values.
DETAIL_COMPONENTS = (
    "total_pushes",
    "merged_prs",
    "closed_issues",
    "pr_reviews",
    "issue_comments",
    "releases",
    "active_days",
)

# Never published: these describe a per-account judgement, not a score.
HIDDEN_FIELDS = ("is_bot_classified", "is_human_verified", "bot_penalty", "bot_evidence")

SEARCH_BUCKETS = "abcdefghijklmnopqrstuvwxyz0123456789"
TAIL_BLOCK_BYTES = 1 << 20


def public_row(row):
    out = {k: v for k, v in row.items() if k not in HIDDEN_FIELDS}
    # A follower tier is a view filter, published only when the count is known.
    if out.get("followers") is not None:
        out["follower_tier"] = follower_tier(out["followers"])
    return out


def sanitize_profiles(directory):
    """Strip hidden fields from public per-profile JSON copies in place."""
    removed = 0
    if not os.path.isdir(directory):
        return 0
    for name in os.listdir(directory):
        if not name.endswith(".json"):
            continue
        path = os.path.join(directory, name)
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not any(k in data for k in HIDDEN_FIELDS):
            continue
        with open(path, "w", encoding="utf-8") as f:
            json.dump(public_row(data), f, separators=(",", ":"), ensure_ascii=False)
        removed += 1
    return removed


def search_bucket(username):
    """First two lower-case alphanumerics, with ``_`` for a missing character.

    ``ErBharatMalhotra`` -> ``er``, ``9lives`` -> ``9l``, ``x`` -> ``x_``, and
    anything that does not start with a letter or digit -> ``_``.
    """
    name = (username or "").lower()
    first = name[:1]
    second = name[1:2]
    if first not in SEARCH_BUCKETS:
        return "_"
    return first + (second if second and second in SEARCH_BUCKETS else "_")


def dedupe_rows(rows):
    """One row per GitHub login, keeping the best (lowest) rank.

    ``data/long_tail.json`` survives across runs and can hold a user who has
    since moved into the detailed slice, which used to produce two ranks for the
    same account. Ranks are still the pipeline's positional value here.
    """
    best = {}
    for row in rows:
        name = str(row.get("username") or "")
        if not name:
            continue
        key = name.lower()
        rank = row.get("rank")
        current = best.get(key)
        if current is None:
            best[key] = row
            continue
        current_rank = current.get("rank")
        if isinstance(rank, int) and (not isinstance(current_rank, int) or rank < current_rank):
            best[key] = row
    return sorted(best.values(), key=lambda u: u.get("rank") or 0)


def search_row(entry, page):
    """Public search record. ``score`` is the absolute 12-month activity count."""
    return [
        entry["username"],
        entry.get("rank"),
        round(float(entry.get("rank_score") or 0), 1),
        "ranked",
        page,
    ]


LEGACY_BUCKETS = SEARCH_BUCKETS + "other"


def legacy_bucket(username):
    """One-character bucket used by the currently deployed badge Worker."""
    first = (username or "").lower()[:1]
    return first if first in SEARCH_BUCKETS else "other"


def write_legacy_shards(listed, directory, chunk_size=CHUNK_SIZE):
    """Plain one-character ``.json`` shards for the currently deployed Worker.

    The live badge Worker still asks for ``/data/search/<first-char>.json``.
    Until it is redeployed it would 404 against the gzip two-character shards and
    every README badge would flip to NOT FOUND. These files cover the listed top
    50,000 (about 2 MB total), which is every account that can already have a
    badge; tail accounts stay NOT FOUND on the old Worker and start working when
    the new one is live.
    """
    groups = {}
    for index, entry in enumerate(listed):
        groups.setdefault(legacy_bucket(entry["username"]), []).append(
            search_row(entry, index // chunk_size + 1)
        )
    for key, rows in groups.items():
        with open(os.path.join(directory, f"{key}.json"), "w", encoding="utf-8") as f:
            json.dump(rows, f, separators=(",", ":"), ensure_ascii=False)
    return sorted(groups)


def ensure_tail(tail_count):
    """Refuse to publish a shrunken board when the caller requires the tail.

    ``data/long_tail.json`` is gitignored, so a checkout used for a fast site
    rebuild does not have it. Without this guard the site silently publishes
    only the detailed top 50,000 and every ranked account below that line
    disappears. ``RGR_REQUIRE_TAIL=1`` turns that into a hard failure.
    """
    if os.environ.get("RGR_REQUIRE_TAIL") == "1" and tail_count <= 0:
        raise SystemExit(
            "refusing to publish: data/long_tail.json is missing or empty, so the "
            "board would shrink to the detailed top 50,000"
        )


def iter_tail_rows(path=LONG_TAIL_PATH, block_size=TAIL_BLOCK_BYTES):
    """Yield the compact long tail row by row without materialising it.

    The tail is a JSON array of either objects (older runs) or
    ``[username, rank, score]`` arrays (current runs). Reading 1.8 GB with
    ``json.load`` needed a second full copy of the board in RAM, which is what
    got the runner killed; ``raw_decode`` over a sliding window keeps memory at
    one block plus one row.
    """
    decoder = json.JSONDecoder()
    try:
        handle = open(path, encoding="utf-8")
    except OSError:
        return
    with handle:
        buf = ""
        pos = 0
        started = False
        while True:
            if pos >= len(buf):
                more = handle.read(block_size)
                if not more:
                    return
                buf = buf[pos:] + more
                pos = 0
            while pos < len(buf) and buf[pos] in " \t\r\n,":
                pos += 1
            if pos >= len(buf):
                continue
            # Only the outer array's opening bracket is structural; a row that is
            # itself an array starts with "[" too, and raw_decode handles that.
            if buf[pos] == "[" and not started:
                started = True
                pos += 1
                continue
            if buf[pos] == "]":
                return
            try:
                obj, end = decoder.raw_decode(buf, pos)
            except ValueError:
                more = handle.read(block_size)
                if not more:
                    return
                buf = buf[pos:] + more
                pos = 0
                continue
            pos = end
            yield obj


def _int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def normalize_tail_row(obj):
    """Turn a tail object or compact array into a dict.

    Arrays carry ``[username, rank, score]`` and, for ranks up to the detail
    limit, the seven activity components after it. Older runs stop at three, so
    the extra fields are only read when present.
    """
    if isinstance(obj, dict):
        return obj if obj.get("username") else None
    if isinstance(obj, (list, tuple)) and obj and obj[0]:
        row = {
            "username": obj[0],
            "rank": obj[1] if len(obj) > 1 else None,
            "rank_score": obj[2] if len(obj) > 2 else None,
        }
        for offset, name in enumerate(DETAIL_COMPONENTS, start=3):
            if len(obj) > offset:
                row[name] = _int_or_none(obj[offset])
        return row
    return None


def detail_prefix(username):
    """First three lower-case alphanumerics, padded with ``_``.

    ``ErBharatMalhotra`` -> ``erb``, ``x`` -> ``x__``, ``-weird`` -> ``_we``.
    """
    name = (username or "").lower()
    chars = [c if c in SEARCH_BUCKETS else "_" for c in name[:DETAIL_PREFIX_LENGTH]]
    return "".join(chars).ljust(DETAIL_PREFIX_LENGTH, "_")


def detail_row(entry):
    """Public breakdown record for the detail layer."""
    row = [
        entry["username"],
        entry.get("rank"),
        round(float(entry.get("rank_score") or 0), 1),
    ]
    row.extend(int(entry.get(name) or 0) for name in DETAIL_COMPONENTS)
    return row


class DetailWriter:
    """Buffer detail rows by 3-character prefix, then write one gzip each.

    ~28,000 distinct prefixes at 250k rows: keeping every output file open the
    way ``_ShardWriter`` does would hit the per-process file-handle limit, so rows
    are grouped in memory (a few tens of MB) and each file is written and closed
    in turn.
    """

    def __init__(self, directory):
        self.directory = directory
        self.groups = {}

    def add(self, entry):
        self.groups.setdefault(detail_prefix(entry["username"]), []).append(detail_row(entry))

    def close(self):
        keys = sorted(self.groups)
        for key in keys:
            with gzip.open(
                os.path.join(self.directory, f"{key}.json.gz"),
                "wt", encoding="utf-8", compresslevel=9,
            ) as handle:
                json.dump(self.groups[key], handle, separators=(",", ":"), ensure_ascii=False)
        total = sum(len(rows) for rows in self.groups.values())
        self.groups = {}
        return keys, total


def load_rows():
    """Detailed rows plus the whole tail, in rank order (small inputs only).

    Kept for tests and tooling. The publishing path streams the tail instead,
    because this function holds every ranked account in memory.
    """
    with open("data/leaderboard.json", encoding="utf-8") as f:
        detailed = json.load(f)
    rows = dedupe_rows([public_row(u) for u in detailed if u.get("username")])
    seen = {u["username"].lower() for u in rows}
    tail_count = 0
    for obj in iter_tail_rows():
        row = normalize_tail_row(obj)
        if not row:
            continue
        key = str(row["username"]).lower()
        if key in seen:
            continue
        seen.add(key)
        rows.append(public_row(row))
        tail_count += 1
    rows.sort(key=lambda u: u.get("rank") or 0)
    detailed_names = {u["username"].lower() for u in detailed if u.get("username")}
    detailed_count = sum(1 for u in rows if (u.get("username") or "").lower() in detailed_names)
    return rows, detailed_count, tail_count


def _write_listed_chunks(rows):
    chunks_dir = os.path.join(PUBLIC_DATA, "chunks")
    os.makedirs(chunks_dir, exist_ok=True)
    for old in os.listdir(chunks_dir):
        if old.endswith(".json"):
            os.remove(os.path.join(chunks_dir, old))
    pages = (len(rows) + CHUNK_SIZE - 1) // CHUNK_SIZE
    for p in range(pages):
        chunk = rows[p * CHUNK_SIZE:(p + 1) * CHUNK_SIZE]
        with open(os.path.join(chunks_dir, f"page_{p + 1}.json"), "w", encoding="utf-8") as f:
            json.dump(chunk, f, separators=(",", ":"), ensure_ascii=False)
    return pages


class _ShardWriter:
    """Append JSON rows to two-character shard files, one pass, gzip-compressed.

    Shards are gzipped at rest (`<key>.json.gz`): the whole search layer is
    ~940 MB plain at 21.8M rows, which does not fit the 1 GB Pages limit, and
    gzip brings it to roughly a tenth of that.
    """

    def __init__(self, directory):
        self.directory = directory
        self.handles = {}
        self.started = {}

    def add(self, key, row):
        handle = self.handles.get(key)
        if handle is None:
            handle = gzip.open(
                os.path.join(self.directory, f"{key}.json.gz"),
                "wt", encoding="utf-8", compresslevel=9,
            )
            handle.write("[")
            self.handles[key] = handle
        if self.started.get(key):
            handle.write(",")
        handle.write(json.dumps(row, separators=(",", ":"), ensure_ascii=False))
        self.started[key] = True

    def close(self):
        for handle in self.handles.values():
            handle.write("]")
            handle.close()
        keys = sorted(self.handles)
        self.handles = {}
        return keys


def main():
    os.makedirs(os.path.join(PUBLIC_DATA, "chunks"), exist_ok=True)

    with open("data/leaderboard.json", encoding="utf-8") as f:
        detailed = json.load(f)
    listed = dedupe_rows([public_row(u) for u in detailed if u.get("username")])
    listed_count = len(listed)
    seen = {u["username"].lower() for u in listed}
    seen.discard("")

    # The full leaderboard is not used by the site (chunks are) and is the single
    # largest published file, so it is not part of the public layer at all.
    raw_public = os.path.join(PUBLIC_DATA, "leaderboard.json")
    if os.path.exists(raw_public):
        os.remove(raw_public)

    sanitize_profiles(os.path.join(PUBLIC_DATA, "profiles"))

    pages = _write_listed_chunks(listed)

    search_dir = os.path.join(PUBLIC_DATA, "search")
    os.makedirs(search_dir, exist_ok=True)
    for old in os.listdir(search_dir):
        if old.endswith(".json") or old.endswith(".json.gz"):
            os.remove(os.path.join(search_dir, old))

    detail_dir = os.path.join(search_dir, "detail")
    if os.path.isdir(detail_dir):
        shutil.rmtree(detail_dir)
    os.makedirs(detail_dir, exist_ok=True)

    # A digest over the exact published board, so any observer can tell whether
    # two snapshots are the same without downloading 21.8M rows. Rows are hashed
    # in rank order as `username\trank\tscore\n`, listed first, then the tail
    # (which is already rank-ordered).
    digest = hashlib.sha256()

    def add_digest(entry):
        score = round(float(entry.get("rank_score") or 0), 1)
        digest.update(f"{entry['username']}\t{entry.get('rank')}\t{score}\n".encode("utf-8"))

    shards = _ShardWriter(search_dir)
    detail = DetailWriter(detail_dir)
    for index, entry in enumerate(listed):
        page = index // CHUNK_SIZE + 1
        add_digest(entry)
        shards.add(search_bucket(entry["username"]), search_row(entry, page))
        if (entry.get("rank") or 0) <= DETAIL_RANK_LIMIT:
            detail.add(entry)

    # Stream the tail: skipped names already listed, one row at a time.
    tail_count = 0
    for obj in iter_tail_rows():
        row = normalize_tail_row(obj)
        if not row:
            continue
        name = str(row["username"])
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        entry = public_row(row)
        add_digest(entry)
        shards.add(search_bucket(name), search_row(entry, 0))
        # Only rows whose tail record actually carries the components: a site
        # rebuild from an older cached long tail has three-field rows, and
        # publishing those as a breakdown would show all-zero components.
        if (entry.get("rank") or 0) <= DETAIL_RANK_LIMIT and "total_pushes" in entry:
            detail.add(entry)
        tail_count += 1

    buckets = shards.close()
    detail_shards, detail_total = detail.close()
    total = listed_count + tail_count
    ensure_tail(tail_count)

    with open(os.path.join(search_dir, "names.json"), "w", encoding="utf-8") as f:
        json.dump([[u["username"], u.get("rank")] for u in listed],
                  f, separators=(",", ":"), ensure_ascii=False)

    # Compatibility for the badge Worker that is live during this rollout.
    write_legacy_shards(listed, search_dir)

    with open(os.path.join(os.path.join(PUBLIC_DATA, "chunks"), "index.json"), "w", encoding="utf-8") as f:
        json.dump({
            "total": total,
            "ranked": total,
            "listed": listed_count,
            "detailed": listed_count,
            "pages": pages,
            "chunk_size": CHUNK_SIZE,
            "bucket_length": BUCKET_LENGTH,
            "schema": SEARCH_SCHEMA,
            "buckets": buckets,
            "names": "names.json",
            "detail_prefix": DETAIL_PREFIX_LENGTH,
            "detail_shards": len(detail_shards),
            "detail_total": detail_total,
            "detail_rank_limit": DETAIL_RANK_LIMIT,
            "snapshot_sha256": digest.hexdigest(),
            "hash_rule": "sha256 of 'username\\trank\\tscore\\n' for every ranked account in rank order",
        }, f)

    # Keep a small manifest so clients can discover the buckets (and the counts)
    # without guessing.
    with open(os.path.join(search_dir, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"total": total, "ranked": total, "listed": listed_count,
                   "detailed": listed_count, "pages": pages,
                   "chunk_size": CHUNK_SIZE, "bucket_length": BUCKET_LENGTH,
                   "schema": SEARCH_SCHEMA, "buckets": buckets,
                   "names": "names.json",
                   "detail_prefix": DETAIL_PREFIX_LENGTH,
                   "detail_shards": len(detail_shards),
                   "detail_total": detail_total,
                   "detail_rank_limit": DETAIL_RANK_LIMIT,
                   "snapshot_sha256": digest.hexdigest(),
                   "hash_rule": "sha256 of 'username\\trank\\tscore\\n' for every ranked account in rank order"}, f)

    stale_search = os.path.join(PUBLIC_DATA, "search.json")
    if os.path.exists(stale_search):
        os.remove(stale_search)

    print(
        f"Chunks: {pages} listed pages x {CHUNK_SIZE} = {listed_count} listed users, "
        f"{total} ranked total ({tail_count} tail), "
        f"{len(buckets)} two-character gzip shards, "
        f"detail: {detail_total} accounts in {len(detail_shards)} three-character shards, "
        f"name index: {listed_count} (classification fields stripped)"
    )


if __name__ == "__main__":
    main()
