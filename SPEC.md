# RealGitRank product specification

**Live site:** `https://realgitrank.bharatdn.com`
**Score version:** `v3-activity`

RealGitRank is an independent, unofficial ranking of public GitHub activity.
It is not a measure of skill, worth, code quality or identity, and it is not
affiliated with GitHub.

## Scoring contract

```text
rank_score = total_pushes + merged_prs + closed_issues
           + pr_reviews + issue_comments + releases
```

| Component | Public event counted |
|---|---|
| `total_pushes` | `PushEvent`; one push is one event, not a commit count |
| `merged_prs` | A pull-request merge reported by the event stream |
| `closed_issues` | An issue closed by the account |
| `pr_reviews` | A pull-request review submitted |
| `issue_comments` | An issue or pull-request comment |
| `releases` | A release published |

The score is an absolute integer event count. There are **no weighted pillars,
percentile normalisation, quality proxies, star/fork multipliers, bot penalties,
human-verification thresholds or 0–1000 cap**.

Rank sorts by score descending, merged PRs descending, then login ascending.
Accounts with zero observed activity are absent from the ranked board. Username lookup may show a verified account with no recorded activity and no numeric rank.

### Window

The score covers the newest 12 complete monthly activity shards plus the
current partial month: at most 13 shards. Monthly shards are idempotent.
Daily appends skip dates already recorded, and a BigQuery-backfilled complete
month is not mixed with daily appends.

### Automation

Accounts matching a public login rule are excluded at ingest/ranking. The rule
covers common `[bot]`, `-bot`, CI, mirror and well-known automation accounts.
There is no per-account bot score or private score adjustment. The number of
excluded accounts is published in `data/status.json`.

Legacy per-account classification fields (`is_bot_classified`,
`is_human_verified`, `bot_penalty`, `bot_evidence`) are never published.

## Activity tiers

Bronze starts at 1 event, Silver at 10, Gold at 50 and Platinum at 200.
Diamond requires at least 200 events and the daily top 1% score cutoff among
tracked positive-score accounts. Include all accounts tied at that cutoff.
The tier policy and population are published in `data/status.json` as
`activity_tiers`. Tiers describe recorded activity and can change as the
rolling window moves. They do not change the v3 score or measure skill.

## Source and attribution limits

GH Archive is a partial mirror of public GitHub events. Activity absent from
the feed cannot be counted. GitHub has trimmed `PushEvent` payloads, so the
pipeline does not estimate commit counts or commit-message quality.

Optional BigQuery adds CI-push attribution for user-owned repositories and
complete-month activity backfills. CI-attributed pushes remain separate from
the six scored components.

Optional GraphQL enrichment provides country, primary language, avatar, bio,
company, repository/follower context and GitHub's own `contributions_1y`.
These fields are context only and never affect rank. Missing enrichment is
shown as unknown rather than zero.

## Validation

`src/pipeline/validate.py` can re-query a deterministic sample of recorded
merge references against the GitHub Pull Request API. A confirmed event must
exist, be merged within the relevant window, and have `merged_by.login` match
the credited account. Unresolvable events are excluded from the match rate.

Validation is optional and rate-limit aware. Until a report contains checked
events, every public surface states **not yet validated**.

## Public product surfaces

- Global leaderboard and username search
- Country/language facets for accounts with enrichment
- Activity-component leaderboards using the same six counters
- Static profile pages for the global top 1,000 and lookup for other accounts
- Static SVG badges showing score and rank only
- `/api/leaderboard.json` and `/api/user/<username>.json`
- `/data/chunks`, `/data/search`, coverage, status and validation JSON
- `llms.txt` for machine consumers
- Methodology, status, movers and sitemap pages

## Delivery and operational requirements

- Static Astro build deployed to GitHub Pages
- Daily GitHub Actions ingest/score job and a fast site-rebuild path
- pytest must pass before the pipeline or site deployment
- Quality gates reject implausible row counts, null usernames, invalid scores,
  distribution shifts and collapsed boards
- `verify_public` must pass before deployment
- A failed ingest fails the run; there is no mock-data or automatic fallback
  chain to a different source
- The last committed/deployed snapshot is not deliberately replaced by a failed
  run, and a failed workflow opens a `pipeline-failure` issue

## Constraints

Infrastructure remains free apart from the domain name: GitHub Pages, GitHub
Actions and git-hosted snapshots. BigQuery and GraphQL are optional. Secrets
stay in GitHub Secrets/local `.env`; `.env`, service-account keys and private
classification sidecars are never committed.
