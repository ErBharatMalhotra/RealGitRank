"""Activity tier policy and snapshot thresholds for public profiles and badges."""

try:
    from .automation_rules import EXCLUDED_LOGIN_REGEX
except ImportError:
    from automation_rules import EXCLUDED_LOGIN_REGEX

TIER_VERSION = "activity-tiers-v1"
TIER_MINIMUMS = (
    ("Bronze", 1),
    ("Silver", 10),
    ("Gold", 50),
    ("Platinum", 200),
)
DIAMOND_MINIMUM = 200


def tier_metadata_from_histogram(histogram):
    """Use the score at ceil(1% of accounts), including all score ties."""
    counts = [(int(score), int(count)) for score, count in histogram
              if score is not None and score > 0 and count > 0]
    counts.sort(reverse=True)
    population = sum(count for _, count in counts)
    target = (population + 99) // 100
    seen = 0
    cutoff = None
    if population:
        for score, count in counts:
            seen += count
            if seen >= target:
                cutoff = max(DIAMOND_MINIMUM, score)
                break
    qualifying = sum(count for score, count in counts if cutoff is not None and score >= cutoff)
    return {
        "version": TIER_VERSION,
        "minimums": [{"name": name, "score": score} for name, score in TIER_MINIMUMS],
        "diamond_cutoff": cutoff,
        "diamond_minimum": DIAMOND_MINIMUM,
        "population": population,
        "diamond_accounts": qualifying,
        "target_fraction": 0.01,
    }


def snapshot_tiers(parquet_path):
    """Use the same positive-score and automation filters as the ranker."""
    import duckdb
    try:
        from .scoring_engine import _SCORE_SQL
    except ImportError:
        from scoring_engine import _SCORE_SQL

    with duckdb.connect() as con:
        histogram = con.execute(
            f"""SELECT ({_SCORE_SQL}) AS score, count(*)
            FROM read_parquet(?)
            WHERE username IS NOT NULL AND username <> ''
              AND ({_SCORE_SQL}) > 0
              AND NOT regexp_matches(lower(username), ?)
            GROUP BY score""",
            [str(parquet_path), EXCLUDED_LOGIN_REGEX],
        ).fetchall()
    return tier_metadata_from_histogram(histogram)


def tier_name(score, policy):
    """Return the published tier for a known score, or None for missing policy."""
    if not isinstance(score, int) or isinstance(score, bool) or score < 0:
        return None
    if not policy or policy.get("version") != TIER_VERSION:
        return None
    if score == 0:
        return "No recorded activity"
    cutoff = policy.get("diamond_cutoff")
    if isinstance(cutoff, int) and score >= cutoff:
        return "Diamond"
    for level in reversed(policy.get("minimums", [])):
        if score >= level["score"]:
            return level["name"]
    return None
