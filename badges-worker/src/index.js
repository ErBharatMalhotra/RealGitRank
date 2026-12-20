/**
 * RealGitRank badge endpoint — per-user SVG for every listed developer.
 *
 * The site itself is static (GitHub Pages), so it can only ship pre-built badge
 * files and caps those at the global top 1,000. This Worker closes that gap
 * without any new database: it reads the published search buckets
 * ([username, rank, score] per first character) from the site origin, keeps the
 * parsed bucket memoised per isolate, and wraps the result in a cacheable SVG.
 *
 *   GET /badges/<username>.svg  -> badge (ranked / listed / not listed)
 *   GET /                       -> short usage page
 */

const ORIGIN = "https://realgitrank.bharatdn.com";
const BUCKETS = "abcdefghijklmnopqrstuvwxyz0123456789";

const MEMO_LIMIT = 6;
const MEMO_TTL_MS = 5 * 60 * 1000;
const BUCKET_CACHE_TTL = 5 * 60;
const RESPONSE_CACHE_TTL = 60 * 60;

const memo = new Map();

// Two-character shards, same rule as the pipeline: "ErBharat" -> "er", a
// one-character login -> "x_", and anything else -> "_".
function bucketKey(name) {
  const value = String(name).toLowerCase();
  const a = value.slice(0, 1);
  const b = value.slice(1, 2);
  if (!/[a-z0-9]/.test(a)) return "_";
  return /[a-z0-9]/.test(b) ? `${a}${b}` : `${a}_`;
}

const SHARD_KEY = /^([a-z0-9]{2}|[a-z0-9]_|_)$/;

// GitHub Pages answers a missing file with its 404 page and a 200 status, so a
// response is only usable when it really is a JSON array.
async function jsonArrayOrNull(res) {
  if (!res || !res.ok) return null;
  const type = String(res.headers.get("content-type") || "").toLowerCase();
  if (!type.includes("json")) return null;
  try {
    const rows = await res.json();
    return Array.isArray(rows) ? rows : null;
  } catch (_) {
    return null;
  }
}

async function fetchShardRows(key) {
  const cached = { cf: { cacheEverything: true, cacheTtl: BUCKET_CACHE_TTL } };
  const gz = await fetch(`${ORIGIN}/data/search/${key}.json.gz`, cached);
  if (gz.ok) {
    if (typeof DecompressionStream === "undefined") return null;
    try {
      const rows = await new Response(gz.body.pipeThrough(new DecompressionStream("gzip"))).json();
      if (Array.isArray(rows)) return rows;
    } catch (_) {
      // fall through to the plain shards below
    }
  }
  const plain = await fetch(`${ORIGIN}/data/search/${key}.json`, cached);
  const direct = await jsonArrayOrNull(plain);
  if (direct) return direct;
  // Last resort: the pre-rollout site published one-character shards. This
  // keeps a freshly deployed Worker answering badges while the site is still
  // serving that layout (the Worker can ship first, safely).
  const legacyKey = key === "_" ? "other" : key.slice(0, 1);
  return jsonArrayOrNull(await fetch(`${ORIGIN}/data/search/${legacyKey}.json`, cached));
}

async function loadBucket(key) {
  if (!SHARD_KEY.test(key)) return null;
  const now = Date.now();
  const hit = memo.get(key);
  if (hit && now - hit.at < MEMO_TTL_MS) {
    // Refresh insertion order so the hottest buckets survive eviction.
    memo.delete(key);
    memo.set(key, hit);
    return hit.index;
  }
  let rows;
  try {
    // gzip two-character shards first, then a plain two-character shard, then
    // the one-character shard from the pre-rollout site.
    rows = await fetchShardRows(key);
  } catch (_) {
    return null;
  }
  if (!Array.isArray(rows)) return null;
  const index = new Map();
  for (const row of rows) {
    if (!Array.isArray(row) || !row[0]) continue;
    const login = String(row[0]);
    index.set(login.toLowerCase(), {
      login,
      rank: Number.isFinite(row[1]) ? row[1] : null,
      score: Number.isFinite(row[2]) ? row[2] : null,
      // Explicit state when the pipeline publishes it; otherwise fall back to
      // the old score-based inference for buckets cached from an older run.
      listed: row[3] === "listed" || (row.length < 4 && !(row[2] > 0)),
    });
  }
  if (memo.size >= MEMO_LIMIT) memo.delete(memo.keys().next().value);
  memo.set(key, { index, at: now });
  return index;
}

function esc(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fit(name, max = 17) {
  const value = String(name);
  return value.length > max ? `${value.slice(0, max - 1)}…` : value;
}

/**
 * Three honest states. A listed account has no rank claim of its own (no public
 * push or merged PR in the window), so it must not be shown as "score 0".
 */
let policyMemo = null;
async function loadPolicy() {
  if (policyMemo && Date.now() - policyMemo.at < 300000) return policyMemo.policy;
  try {
    const res = await fetch(ORIGIN + "/data/status.json", { cf: { cacheEverything: true, cacheTtl: 300 } });
    if (!res.ok) return null;
    const status = await res.json();
    const policy = status.activity_tiers && { ...status.activity_tiers, snapshot_at: status.last_run_utc || null };
    if (!policy || policy.version !== "activity-tiers-v1") return null;
    policyMemo = { at: Date.now(), policy };
    return policy;
  } catch (_) { return null; }
}

function tierName(score, policy) {
  if (!Number.isSafeInteger(score) || score < 0 || !policy ||
      policy.version !== "activity-tiers-v1" || !Array.isArray(policy.minimums)) return null;
  if (score === 0) return "No recorded activity";
  if (Number.isSafeInteger(policy.diamond_cutoff) && score >= policy.diamond_cutoff) return "Diamond";
  const levels = policy.minimums.filter(t => typeof t.name === "string" &&
    Number.isSafeInteger(t.score) && t.score > 0).sort((a, b) => b.score - a.score);
  return levels.find(t => score >= t.score)?.name || null;
}

function badgeSvg(user, policy, stateOverride = null) {
  const state = stateOverride || (!user ? "unknown" : user.listed ? "listed" : "ranked");
  const score = state === "ranked" && Number.isFinite(user.score) ? String(Math.round(user.score)) : "-";
  const tier = state === "ranked" ? tierName(user.score, policy) : null;
  const colors = {
    Bronze: ["#78350f", "#92400e"], Silver: ["#334155", "#475569"],
    Gold: ["#854d0e", "#a16207"], Platinum: ["#4338ca", "#4f46e5"],
    Diamond: ["#075985", "#0369a1"]
  };
  const [from, to] = colors[tier] || ["#1e293b", "#334155"];
  const handle = user ? "@" + fit(user.login, 16) : "@your-username";
  const caption = tier || (state === "inactive" ? "No recorded activity" :
    state === "ranked" ? "12-mo activity" : state === "listed" ? "Listed" : "Open RealGitRank to check");
  const headline = tier || (state === "inactive" ? "No activity" : handle);
  const footnote = tier ? handle : caption;
  const unit = state === "ranked" ? "ACTIVITY" : state === "inactive" ? "NO EVENTS" : "NOT FOUND";
  return `<svg xmlns="http://www.w3.org/2000/svg" width="220" height="64" viewBox="0 0 220 64" role="img" aria-label="RealGitRank badge">
  <defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="${from}"/><stop offset="100%" stop-color="${to}"/></linearGradient></defs>
  <rect width="220" height="64" rx="10" fill="url(#bg)"/>
  <text x="14" y="18" font-family="Segoe UI,Arial,sans-serif" font-size="10" font-weight="700" fill="#fff" opacity=".75" letter-spacing="1">REALGITRANK</text>
  <text x="14" y="40" font-family="Segoe UI,Arial,sans-serif" font-size="15" font-weight="800" fill="#fff">${esc(headline)}</text>
  <text x="14" y="56" font-family="Segoe UI,Arial,sans-serif" font-size="10" fill="#fff" opacity=".85">${esc(footnote)}</text>
  <rect x="150" y="8" width="58" height="48" rx="6" fill="#fff" opacity=".12"/>
  <text x="179" y="34" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-size="19" font-weight="900" fill="#fff">${esc(score)}</text>
  <text x="179" y="48" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-size="8" fill="#fff">${unit}</text>
</svg>`;
}

function svgResponse(svg) {
  return new Response(svg, {
    headers: {
      "content-type": "image/svg+xml; charset=utf-8",
      "cache-control": `public, max-age=1800, s-maxage=${RESPONSE_CACHE_TTL}, stale-while-revalidate=86400`,
      "access-control-allow-origin": "*",
      "x-content-type-options": "nosniff",
    },
  });
}

function landing() {
  const body = `<!doctype html><meta charset="utf-8"><title>RealGitRank badges</title>
<body style="font-family:system-ui,sans-serif;max-width:640px;margin:40px auto;padding:0 16px;line-height:1.55;color:#0f172a">
<h1>RealGitRank badges</h1>
<p>Per-user SVG badge for every listed developer, not just the global top 1,000.</p>
<pre style="background:#f1f5f9;padding:12px;border-radius:8px;overflow:auto">[![RealGitRank](https://HOST/badges/your-username.svg)](https://realgitrank.bharatdn.com/profile/your-username)</pre>
<p>States: <strong>12-month activity + rank</strong> when the account is ranked, <strong>LISTED</strong> for a bucket cached from an older snapshot, <strong>NOT FOUND</strong> when the username is not in the snapshot. The number is an absolute count of public pushes, merged PRs, issues, reviews, comments and releases.</p>
<p><a href="https://realgitrank.bharatdn.com/">Leaderboard</a> · <a href="https://realgitrank.bharatdn.com/methodology/">Methodology</a></p>`;
  return new Response(body, {
    headers: {
      "content-type": "text/html; charset=utf-8",
      "cache-control": "public, max-age=3600, s-maxage=86400",
    },
  });
}

export default {
  async fetch(request) {
    try {
      return await handle(request);
    } catch (error) {
      // Never let the runtime answer with its generic 502: a badge URL is
      // hot-linked from READMEs, so a failure must still be a readable answer.
      return new Response(
        `RealGitRank badge error\n${error && (error.stack || error.message || error)}`,
        { status: 503, headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "no-store" } },
      );
    }
  },
};

async function snapshotUser(raw) {
  const key = bucketKey(raw);
  let index = await loadBucket(key);
  if (!index) {
    try {
      const res = await fetch(ORIGIN + "/data/search/index.json");
      const manifest = res.ok ? await res.json() : null;
      if (Array.isArray(manifest?.buckets) && !manifest.buckets.includes(key)) index = new Map();
    } catch (_) { /* Snapshot unavailable. */ }
  }
  return { available: Boolean(index), user: index?.get(raw.toLowerCase()) || null };
}

function jsonResponse(data, status = 200) {
  return Response.json(data, { status, headers: {
    "access-control-allow-origin": "*",
    "cache-control": status === 200 ? "public, max-age=60, s-maxage=300" : "no-store",
    "x-content-type-options": "nosniff"
  } });
}

async function tierResponse(raw) {
  if (!/^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$/.test(raw) || raw.includes("--"))
    return jsonResponse({ error: "invalid_username" }, 400);
  const [snapshot, policy] = await Promise.all([snapshotUser(raw), loadPolicy()]);
  if (!snapshot.available || !policy) return jsonResponse({ error: "snapshot_unavailable" }, 503);
  if (!snapshot.user || snapshot.user.listed || !(snapshot.user.score > 0))
    return jsonResponse({ error: "not_recorded" }, 404);
  const user = snapshot.user;
  const tier = tierName(user.score, policy);
  if (!tier) return jsonResponse({ error: "policy_unavailable" }, 503);
  return jsonResponse({ username: user.login, tier, score: user.score, rank: user.rank,
    snapshot_at: policy.snapshot_at, diamond_cutoff: policy.diamond_cutoff,
    population: policy.population, version: policy.version });
}

async function handle(request) {
    const url = new URL(request.url);
    if (request.method !== "GET" && request.method !== "HEAD") {
      return new Response("Method not allowed", { status: 405, headers: { allow: "GET, HEAD" } });
    }

    const path = url.pathname.replace(/\/+$/, "");
    if (path === "" || path === "/") return landing();
    const tierMatch = path.match(/^\/api\/tier\/([^/]+)$/);
    if (tierMatch) {
      try { return await tierResponse(decodeURIComponent(tierMatch[1])); }
      catch (_) { return jsonResponse({ error: "invalid_request" }, 400); }
    }

    // Deployment diagnostic: which step of a badge request works on this runtime.
    if (path === "/__diag") {
      const out = { hasCaches: typeof caches !== "undefined", cacheDefault: false, bucket: null, rows: 0, error: null };
      try {
        out.cacheDefault = Boolean(caches && caches.default);
      } catch (error) {
        out.error = `caches: ${error.message}`;
      }
      try {
        const res = await fetch(`${ORIGIN}/data/search/ma.json.gz`, { cf: { cacheEverything: true, cacheTtl: 60 } });
        out.bucket = res.status;
        if (res.ok && typeof DecompressionStream !== "undefined") {
          const rows = await new Response(res.body.pipeThrough(new DecompressionStream("gzip"))).json();
          out.rows = Array.isArray(rows) ? rows.length : -1;
        }
      } catch (error) {
        out.error = `fetch: ${error.message}`;
      }
      return new Response(JSON.stringify(out), { headers: { "content-type": "application/json" } });
    }

    const match = path.match(/^\/(?:badges\/)?([^/]+?)(?:\.svg)?$/i);
    const raw = match && decodeURIComponent(match[1]);
    if (!raw || !/^[A-Za-z0-9-]{1,39}$/.test(raw)) {
      return new Response("Badge not found", { status: 400 });
    }
    const snapshot = await snapshotUser(raw);
    const index = snapshot.available;
    const user = snapshot.user;
    // No Cache API here: this runtime does not permit caches.default. The SVG is
    // cacheable at the edge through its own cache-control header, and the bucket
    // JSON is memoised in the isolate (plus edge-cached by its cf options).
    if (user) return svgResponse(badgeSvg(user, await loadPolicy()));
    if (!index) return new Response("Badge data unavailable", { status: 503, headers: { "cache-control": "no-store" } });
    if (/-bot$|^bot-|-ci$|^dependabot|^renovate|^github-actions|^mergify|^snyk-bot|^greenkeeper|-automation$|-mirror$|^copilot$/i.test(raw)) return svgResponse(badgeSvg(null, null));
    try {
      const res = await fetch("https://api.github.com/users/" + encodeURIComponent(raw), {
        headers: { "Accept": "application/vnd.github+json", "User-Agent": "RealGitRank-Badges" }
      });
      if (res.status === 404) return svgResponse(badgeSvg(null, null));
      if (!res.ok) throw new Error("GitHub unavailable");
      const account = await res.json();
      if (typeof account.login !== "string" || !/^[A-Za-z0-9-]{1,39}$/.test(account.login)) throw new Error("Invalid GitHub response");
      if (account.login.toLowerCase() !== raw.toLowerCase()) {
        return Response.redirect(new URL("/badges/" + account.login + ".svg", url).toString(), 302);
      }
      if (account.type !== "User") return svgResponse(badgeSvg(null, null));
      return svgResponse(badgeSvg({ login: account.login, score: 0 }, await loadPolicy(), "inactive"));
    } catch (_) {
      return new Response("Badge data unavailable", { status: 503, headers: { "cache-control": "no-store" } });
    }
}
