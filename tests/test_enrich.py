"""Enrichment parsing: lifetime portfolio context comes from GitHub GraphQL."""
import json

import enrich


class _Resp:
    def __init__(self, payload):
        self._payload = payload

    def read(self):
        return json.dumps(self._payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_graphql(monkeypatch, payload):
    monkeypatch.setattr(enrich, "TOKEN", "test-token")
    monkeypatch.setattr(enrich.urllib.request, "urlopen", lambda req, timeout=30: _Resp(payload))
    return payload


def test_portfolio_fields_are_parsed(monkeypatch):
    fake_graphql(monkeypatch, {"data": {"u0": {
        "login": "dev",
        "location": "Mumbai, India",
        "avatarUrl": "https://example/avatar.png",
        "bio": "",
        "company": "@acme",
        "followers": {"totalCount": 588},
        "contributionsCollection": {
            "totalCommitContributions": 1973,
            "restrictedContributionsCount": 2385,
            "contributionCalendar": {"totalContributions": 5120},
        },
        "repositories": {
            "totalCount": 49,
            "nodes": [{"stargazerCount": 20}, {"stargazerCount": 13}, {"stargazerCount": 0}],
        },
    }}})

    info = enrich.gql_query(["dev"])["dev"]
    assert info["followers"] == 588
    assert info["commits_1y"] == 4358  # public + restricted contributions
    assert info["contributions_1y"] == 5120  # GitHub's own profile number
    assert info["stars_total"] == 33
    assert info["repos_total"] == 49
    assert info["location"] == "Mumbai, India"


def test_missing_users_are_skipped_and_requests_name_the_portfolio_fields(monkeypatch):
    calls = []

    def fake_urlopen(req, timeout=30):
        calls.append(json.loads(req.data.decode())["query"])
        return _Resp({"data": {"u0": None}})

    monkeypatch.setattr(enrich, "TOKEN", "test-token")
    monkeypatch.setattr(enrich.urllib.request, "urlopen", fake_urlopen)

    assert enrich.gql_query(["ghost"]) == {}
    assert "contributionsCollection" in calls[0]
    assert "contributionCalendar" in calls[0]
    assert "stargazerCount" in calls[0]


def test_language_enrichment_is_cached_resumable_and_country_first(monkeypatch, tmp_path):
    """The committed cache is the memory; known-country rows are fetched first."""
    data = tmp_path / "data"
    data.mkdir()
    (data / "leaderboard.json").write_text(json.dumps([
        {"username": "plain", "rank": 1, "country": ""},
        {"username": "known", "rank": 5, "country": "India"},
        {"username": "cached", "rank": 3, "country": "India"},
    ]), encoding="utf-8")
    (data / "language_cache.json").write_text(json.dumps({"cached": "Go"}), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    queries = []

    def fake_urlopen(req, timeout=30):
        queries.append(json.loads(req.data.decode())["query"])
        return _Resp({"data": {
            "u0": {"repositories": {"nodes": [{"primaryLanguage": {"name": "Python"}}]}},
            "u1": {"repositories": {"nodes": [{"primaryLanguage": {"name": "Python"}}]}},
        }})

    monkeypatch.setattr(enrich, "TOKEN", "test-token")
    monkeypatch.setattr(enrich.urllib.request, "urlopen", fake_urlopen)

    assert enrich.enrich_language(top_n=10, batch_sleep=0) is True

    assert len(queries) == 1
    # Country known first, even though "plain" has the better rank.
    assert queries[0].index("known") < queries[0].index("plain")
    # An already cached account is never paid for again.
    assert "cached" not in queries[0]

    cache = json.loads((data / "language_cache.json").read_text(encoding="utf-8"))
    assert cache["known"] == "Python" and cache["plain"] == "Python"
    lb = json.loads((data / "leaderboard.json").read_text(encoding="utf-8"))
    by_name = {u["username"]: u for u in lb}
    assert by_name["known"]["primary_language"] == "Python"
    assert by_name["cached"]["primary_language"] == "Go"


def test_missing_calendar_defaults_to_zero(monkeypatch):
    fake_graphql(monkeypatch, {"data": {"u0": {
        "login": "dev",
        "contributionsCollection": {"totalCommitContributions": 4},
    }}})

    info = enrich.gql_query(["dev"])["dev"]
    assert info["contributions_1y"] == 0
    assert info["commits_1y"] == 4
