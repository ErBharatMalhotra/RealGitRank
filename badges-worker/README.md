# RealGitRank badge Worker

The Worker renders README badges from the published search shards and
`data/status.json`. It requires no database.

```text
GET /badges/<username>.svg
GET /api/tier/<username>
GET /
```

Ranked accounts show their activity tier and score. The daily
`activity_tiers` policy supplies the Diamond cutoff. Accounts absent from
the snapshot are checked against the GitHub public user API. A valid user
with no recorded activity receives a neutral badge. Failed lookups return
503 so an outage cannot be mistaken for zero activity.

The tier API returns the published username, tier, score, rank, snapshot date,
Diamond cutoff, population and policy version for ranked accounts. It returns
404 for accounts without a recorded tier and 503 when the snapshot or policy
is unavailable. Consumers should hide the tier on either response.

The Worker caches search buckets and tier policy in memory for five minutes.
Badge responses also have an HTTP cache lifetime. Changes can take time to
appear after a snapshot is deployed.

## Local checks

```bash
node badges-worker/test.mjs
```

## Deployment

Deploy `src/index.js` using the manifest in `sites.json`. Publish a site
snapshot containing `activity_tiers` before deploying the Worker to show
tiers on badges. The Worker supports older snapshots without tier labels.
