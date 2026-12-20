# RealGitRank (`realgitrank.bharatdn.com`)

> A free GitHub developer activity leaderboard built from real public events.

**Methodology: score v3 (`v3-activity`).** A rank is one absolute count over a
rolling 12-month window:

```text
rank_score = total_pushes + merged_prs + closed_issues
           + pr_reviews + issue_comments + releases
```

The window contains 12 complete monthly shards plus the current partial month
(13 shards). The score uses no percentiles, pillar weights, bot
penalties or 0–1000 scale. Ties break by merged PRs descending, then login
ascending. Accounts with no observed public activity are absent from the ranked board and can be looked up by username.

Automation is excluded by a public login-name rule, not a hidden score
adjustment. The published score, source coverage, automation-exclusion count
and validation status are available at `/methodology/`, `/status/`,
`data/coverage.json` and `data/status.json`. Empty validation reports are shown
as **not yet validated**; the site never presents unchecked events as verified.

There is no mock-data fallback: if real ingest fails, the run fails instead of
publishing invented numbers.

## Activity tiers

Profiles and badges show Bronze (1–9), Silver (10–49), Gold (50–199) and
Platinum (200+) from the activity score. Diamond requires at least 200 events
and the daily top 1% cutoff among tracked positive-score accounts. All ties
at the cutoff qualify. Tiers describe public activity and do not measure skill.
The snapshot publishes the policy in `data/status.json` under `activity_tiers`.

## Architecture

```text
gharchive.org hourly JSON.gz
  -> daily rolling shards (30-day seed/detail store)
  -> monthly activity shards (the 12-month score source)
  -> numpy columnar merge + DuckDB streaming rank
  -> detailed leaderboard + compact long tail
  -> public chunks, gzip search/detail shards, static JSON API
  -> Astro static build on GitHub Pages
```

BigQuery is an **optional add-on**, not a fallback chain. It supplies CI-push
attribution and complete-month backfills when `GCP_PROJECT_ID` and `GCP_SA_KEY`
are configured. Missing credentials skip those steps. GraphQL enrichment is
also optional and supplies context such as country, language, avatar, bio,
followers and GitHub's own contribution count; none of it is scored.

## Requirements

- Python 3.12+ for ingestion, scoring and publishing
- Node.js 20+ for the Astro frontend and type checks
- Optional Google Cloud service account for BigQuery
- Optional GitHub token for GraphQL enrichment and merge validation

## Repository layout

```text
RealGitRank/
├── SPEC.md               # Shipped product and scoring contract
├── DATA_PIPELINE.md      # Actual data flow and operating limits
├── RUNBOOK.md            # Deploy, recovery and maintenance procedures
├── .env.example          # Documented environment variables (no secrets)
├── requirements.txt      # Pinned Python dependencies, including pytest
├── config/pipeline.yaml  # Quality-gate thresholds and descriptive settings
├── data/                 # JSON, gzip JSON and Parquet snapshots (no SQLite)
├── scripts/bigquery/     # SQL used by the optional BigQuery add-on
├── src/pipeline/         # Ingest, activity store, ranking and publishing
├── tests/                # pytest suite run locally and in CI
└── web/                  # Astro static frontend (GitHub Pages)
```

## Local development and verification

```bash
pip install -r requirements.txt
python -m pytest tests/ -q
python -m src.pipeline.quality_gates
python -m src.pipeline.verify_public
cd web
npm ci
npm test
npm run build
```

For an offline pipeline rebuild using existing rolling/monthly shards, set
`RGR_OFFLINE=1`. Never commit local regenerated `data/` snapshots; the daily
workflow owns those commits.

## Shipped features

- Global absolute-activity leaderboard with username search
- Country and language facets for enriched accounts, with published coverage
- Static per-user JSON, public chunk pages and gzip search/detail shards
- Daily history, rank/score movement and profile sparklines
- Static SVG score/rank badges (no “verified human” or bot-classification seal)
- Optional independent re-checking of counted merged PRs against GitHub
- Automated tests, data-quality gates and public-payload consistency checks

## Operating cost

- Hosting: GitHub Pages with a custom domain and HTTPS
- Compute: GitHub Actions on a public repository
- Data store: the git repository, plus a CI artifact for the gitignored long tail
- No paid database, paid monitoring or required BigQuery spend

The custom domain renewal is the only recurring paid item. See `RUNBOOK.md`.
