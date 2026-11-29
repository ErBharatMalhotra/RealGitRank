// Local check without wrangler: stubs fetch and exercises the three badge
// states, explicit ranked/listed records, caching headers, and the not-found path.
import assert from "node:assert/strict";
import { gzipSync } from "node:zlib";
import worker from "./src/index.js";

const BUCKET = [
  ["mattpocock", 1, 873.9, "ranked", 1],
  ["emptyowner", null, 0, "listed", 3400],
  ["CaseUser", 30061, 705.1, "ranked", 121],
  ["zoe", 12, 50.4, "ranked", 1],
];

let bucketFetches = 0;
let legacyRollout = false;
globalThis.fetch = async (url) => {
  bucketFetches += 1;
  const href = String(url);
  if (!href.startsWith("https://realgitrank.bharatdn.com/data/search/")) {
    throw new Error(`unexpected fetch ${href}`);
  }
  if (legacyRollout) {
    // A Worker deployed before the site: no two-character shards exist yet, only
    // the old one-character /data/search/z.json. GitHub Pages answers a missing
    // file with its 404 page *and a 200 status*, which is why the Worker checks
    // the content type before trusting a response.
    if (href.endsWith("/z.json")) {
      return new Response(JSON.stringify(BUCKET), {
        status: 200,
        headers: { "content-type": "application/json" },
      });
    }
    if (href.endsWith("/zo.json")) {
      return new Response("<!doctype html><title>Not Found</title>", {
        status: 200,
        headers: { "content-type": "text/html" },
      });
    }
    return new Response("missing", { status: 404 });
  }
  // Shards are gzip files at rest (`<key>.json.gz`).
  return new Response(gzipSync(JSON.stringify(BUCKET)), {
    status: 200,
    headers: { "content-type": "application/gzip" },
  });
};

const call = (path) => worker.fetch(new Request(`https://badges.example${path}`));

const ranked = await call("/badges/mattpocock.svg");
const rankedBody = await ranked.text();
assert.ok(ranked.status === 200, "ranked status");
assert.ok(rankedBody.includes(">874<"), "ranked score rendered (rounded)");
assert.ok(rankedBody.includes("#1"), "rank rendered");
assert.ok((ranked.headers.get("content-type") || "").includes("image/svg+xml"), "svg content type");
assert.ok((ranked.headers.get("cache-control") || "").includes("s-maxage"), "cache header");

const listed = await (await call("/badges/emptyowner.svg")).text();
assert.ok(listed.includes("LISTED") && !listed.includes(">0<"), "listed state claims no zero score");
assert.ok(!listed.includes("#null") && !listed.includes("null"), "listed state prints no rank");

const missing = await (await call("/badges/nobodyhere.svg")).text();
assert.ok(missing.includes("NOT FOUND"), "unknown user state");

const mixed = await (await call("/CaseUser.svg")).text();
assert.ok(mixed.includes("705"), "case-insensitive lookup");

const bad = await call("/badges/!!.svg");
assert.equal(bad.status, 400, "invalid username rejected");

const landing = await call("/");
assert.ok((await landing.text()).includes("Per-user SVG badge"), "landing page");

// The bucket must be fetched once and then served from the isolate memo, even
// across usernames and repeat hits (the runtime has no Cache API here).
// The memo keeps the 3 most recent buckets, so re-request those two.
const before = bucketFetches;
await call("/badges/CaseUser.svg");
await call("/badges/nobodyhere.svg");
assert.equal(bucketFetches, before, "bucket was refetched unnecessarily");

// Worker-first rollout: the site still serves one-character shards only.
legacyRollout = true;
const legacy = await (await call("/badges/zoe.svg")).text();
assert.ok(legacy.includes("50"), "one-character fallback still finds the user");
assert.ok(legacy.includes("#12"), "one-character fallback keeps the rank");
legacyRollout = false;

console.log("badge worker checks passed");
