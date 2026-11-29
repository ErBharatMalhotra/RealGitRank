import json

from static_api import (
    SITE,
    build_leaderboard,
    build_user,
    compact_user,
    follower_tier,
    generate,
    llms_text,
)


def entry(rank=1, **extra):
    row = {
        "username": f"dev{rank}",
        "rank": rank,
        "rank_score": 100.0,
        "activity": 100,
        "country": "India",
        "primary_language": "Python",
        "merged_prs": 12,
        "is_human_verified": True,
        "is_bot_classified": False,
        "bot_penalty": 0.0,
        "bot_evidence": True,
        "avatar_url": "https://avatars.githubusercontent.com/u/1",
    }
    row.update(extra)
    return row


def test_compact_user_projects_documented_fields_and_urls():
    record = compact_user(entry(3, rank_delta=2, score_delta=1.5))
    assert record["username"] == "dev3"
    assert record["rank_delta"] == 2 and record["score_delta"] == 1.5
    assert record["profile_url"] == f"{SITE}/profile/dev3"
    assert record["badge_url"] == f"{SITE}/badges/dev3.svg"
    assert record["api_url"] == f"{SITE}/api/user/dev3.json"
    assert "bio" not in record
    assert "avatar_url" not in record


def test_compact_user_never_publishes_per_account_classification():
    for record in (compact_user(entry(3)), compact_user(entry(3), {}, include_heavy=True)):
        for key in ("is_human_verified", "is_bot_classified", "bot_penalty", "bot_evidence"):
            assert key not in record


def test_leaderboard_publishes_disclaimer_and_correction_link():
    payload = build_leaderboard([entry(1)], {}, "2026-11-21")
    assert payload["correction_url"].startswith("https://github.com/")
    assert "not a statement of fact" in payload["disclaimer"]


def test_compact_user_include_heavy_keeps_profile_fields():
    record = compact_user(entry(3), {"bio": "Builder"}, include_heavy=True)
    assert record["bio"] == "Builder"
    assert record["avatar_url"].startswith("https://avatars.githubusercontent.com/")


def test_compact_user_uses_default_badge_outside_top_1000():
    assert compact_user(entry(1001))["badge_url"] == f"{SITE}/badges/default.svg"


def test_compact_user_links_outside_top_1000_to_github():
    # Only the top 1,000 have pre-rendered pages and per-user JSON.
    record = compact_user(entry(1001))
    assert record["profile_url"] == "https://github.com/dev1001"
    assert "api_url" not in record
    top = compact_user(entry(1000))
    assert top["profile_url"] == f"{SITE}/profile/dev1000"
    assert top["api_url"] == f"{SITE}/api/user/dev1000.json"


def test_compact_user_without_profile_page_links_to_github():
    record = compact_user(entry(5), has_profile=False)
    assert record["profile_url"] == "https://github.com/dev5"
    assert "api_url" not in record


def test_compact_user_merges_profile_extras():
    profile = {
        "company": "Acme",
        "bio": "Builder",
        "history": [{"d": "2026-11-21", "r": 3, "s": 99.0}],
    }
    record = compact_user(entry(3), profile)
    assert record["company"] == "Acme"
    assert "bio" not in record  # heavy fields stay in the per-user payload
    assert "history" not in record  # leaderboard stays compact
    assert compact_user(entry(3), profile, include_heavy=True)["bio"] == "Builder"


def test_build_user_includes_history():
    profile = {"history": [{"d": "2026-11-21", "r": 3, "s": 99.0}]}
    payload = build_user(entry(3), profile, {"last_run_utc": "2026-11-21T06:00:00Z"}, "2026-11-21")
    assert payload["snapshot_date"] == "2026-11-21"
    assert payload["user"]["history"] == profile["history"]
    assert payload["user"]["avatar_url"].startswith("https://avatars.githubusercontent.com/")


def test_build_user_reads_counted_merges_from_profile():
    # Evidence lives in data/profiles/<name>.json, not in the leaderboard row.
    profile = {"counted_merges": [{"repo": "acme/app", "prs": 4}]}
    payload = build_user(entry(3), profile, {"last_run_utc": "x"}, "2026-11-21")
    assert payload["user"]["counted_merges"] == profile["counted_merges"]
    assert payload["user"]["rank_score"] == 100.0


def test_build_leaderboard_metadata_and_count():
    payload = build_leaderboard([entry(1), entry(2)], {"source": "real", "last_run_utc": "x"}, "2026-11-21")
    assert payload["count"] == 2
    assert len(payload["users"]) == 2
    assert payload["site"] == SITE
    assert payload["score_unit"].startswith("public GitHub activity")
    assert payload["activity_components"]["merged_prs"] == "Merged pull requests"
    assert "weights" not in payload and "tier_bands" not in payload
    assert payload["url_templates"]["user_api"].endswith("{username}.json")


def test_llms_text_lists_endpoints_and_top_users():
    payload = build_leaderboard([entry(1, rank_score=120.5)], {"source": "real"}, "2026-11-21")
    text = llms_text(payload, payload)
    assert text.startswith("# RealGitRank")
    assert f"{SITE}/api/leaderboard.json" in text
    assert f"{SITE}/api/user/dev1.json" in text
    assert "dev1 — 120.5 activity events" in text
    assert "rank_score = total_pushes + merged_prs" in text


def test_generate_writes_leaderboard_user_files_and_llms(tmp_path):
    lb_path = tmp_path / "leaderboard.json"
    lb_path.write_text(json.dumps([entry(1), entry(2)]), encoding="utf-8")
    status_path = tmp_path / "status.json"
    status_path.write_text(json.dumps({"last_run_utc": "2026-11-21T06:00:00Z", "source": "real"}), encoding="utf-8")
    profiles = tmp_path / "profiles"
    profiles.mkdir()
    (profiles / "dev1.json").write_text(json.dumps({"username": "dev1", "company": "Acme"}), encoding="utf-8")

    generate(
        leaderboard_path=str(lb_path),
        out_dir=str(tmp_path / "api"),
        llms_path=str(tmp_path / "llms.txt"),
        status_path=str(status_path),
        profiles_dir=str(profiles),
        history_dir=str(tmp_path / "missing-history"),
    )

    board = json.loads((tmp_path / "api" / "leaderboard.json").read_text(encoding="utf-8"))
    assert board["count"] == 2
    assert "avatar_url" not in board["users"][0]
    user = json.loads((tmp_path / "api" / "user" / "dev1.json").read_text(encoding="utf-8"))
    assert user["user"]["company"] == "Acme"
    assert user["user"]["avatar_url"].startswith("https://avatars.githubusercontent.com/")
    # Per-user files exist only for the top 1,000 (dev1 has a profile, dev2 not).
    assert not (tmp_path / "api" / "user" / "dev2.json").exists()
    assert "api_url" in user["user"]
    assert (tmp_path / "llms.txt").read_text(encoding="utf-8").startswith("# RealGitRank")


def test_follower_tier_buckets():
    assert follower_tier(None) == "unknown"
    assert follower_tier(0) == "0"
    assert follower_tier(1) == "1-49"
    assert follower_tier(49) == "1-49"
    assert follower_tier(50) == "50-99"
    assert follower_tier(99) == "50-99"
    assert follower_tier(100) == "100-199"
    assert follower_tier(199) == "100-199"
    assert follower_tier(200) == "200-299"
    assert follower_tier(299) == "200-299"
    assert follower_tier(300) == "300-499"
    assert follower_tier(499) == "300-499"
    assert follower_tier(500) == "500+"
    assert follower_tier(50_000) == "500+"


def test_compact_user_publishes_follower_tier_only_when_enriched():
    # Enriched: a real 0 is published as tier "0", not "unknown".
    assert compact_user(entry(3, followers=0))["follower_tier"] == "0"
    assert compact_user(entry(3, followers=120))["follower_tier"] == "100-199"
    # Unenriched: no followers field, so no tier at all (client shows Unknown).
    assert "follower_tier" not in compact_user(entry(4))


def test_compact_user_reads_follower_tier_from_profile():
    record = compact_user(entry(5), {"followers": 42})
    assert record["follower_tier"] == "1-49"
