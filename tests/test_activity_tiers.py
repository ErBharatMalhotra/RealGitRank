from src.pipeline.activity_tiers import snapshot_tiers, tier_metadata_from_histogram, tier_name


def test_cutoff_includes_ties_and_respects_floor():
    policy = tier_metadata_from_histogram([(900, 1), (415, 2), (10, 197)])
    assert policy["population"] == 200
    assert policy["diamond_cutoff"] == 415
    assert policy["diamond_accounts"] == 3
    policy = tier_metadata_from_histogram([(900, 1), (415, 3), (10, 196)])
    assert policy["diamond_cutoff"] == 415
    policy = tier_metadata_from_histogram([(415, 3), (10, 197)])
    assert policy["diamond_accounts"] == 3
    assert tier_metadata_from_histogram([(10, 100)])["diamond_accounts"] == 0
    assert tier_metadata_from_histogram([])["diamond_cutoff"] is None


def test_tier_boundaries():
    policy = tier_metadata_from_histogram([(415, 1), (1, 99)])
    for score, expected in [(0, "No recorded activity"), (1, "Bronze"), (9, "Bronze"),
                            (10, "Silver"), (49, "Silver"), (50, "Gold"),
                            (199, "Gold"), (200, "Platinum"), (414, "Platinum"),
                            (415, "Diamond")]:
        assert tier_name(score, policy) == expected
    assert tier_name(None, policy) is None
    assert tier_name(10, None) is None


def test_snapshot_uses_ranker_filters(tmp_path):
    import duckdb
    path = tmp_path / "activity.parquet"
    con = duckdb.connect()
    con.execute("""CREATE TABLE activity AS SELECT * FROM (VALUES
        ('alice', 3, 0, 0, 0, 0, 0),
        ('bob', 0, 1, 0, 0, 0, 0),
        ('dependabot', 9999, 0, 0, 0, 0, 0),
        ('idle', 0, 0, 0, 0, 0, 0)
    ) t(username,total_pushes,merged_prs,closed_issues,pr_reviews,issue_comments,releases)""")
    con.table("activity").write_parquet(str(path))
    con.close()
    policy = snapshot_tiers(path)
    assert policy["population"] == 2
    assert policy["diamond_accounts"] == 0
