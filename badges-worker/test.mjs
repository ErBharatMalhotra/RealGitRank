import assert from "node:assert/strict";
import { gzipSync } from "node:zlib";
import worker from "./src/index.js";
import { activityTier } from "../web/public/activity-tiers.js";

const policy = {
  version: "activity-tiers-v1",
  minimums: [{name:"Bronze",score:1},{name:"Silver",score:10},{name:"Gold",score:50},{name:"Platinum",score:200}],
  diamond_cutoff: 415, population: 21844241
};
const rows = [["alice", 1, 415, "ranked", 1], ["bob", 2, 50, "ranked", 1]];
let failShard = false;
globalThis.fetch = async url => {
  const path = String(url);
  if (path.endsWith("/data/status.json")) return Response.json({activity_tiers: policy});
  if (path.startsWith("https://api.github.com/users/")) {
    const name = path.split("/").pop();
    if (name === "newuser") return Response.json({login:name,type:"User"});
    if (name === "limited") return new Response("", {status:403});
    return new Response("", {status:404});
  }
  if (path.includes("/data/search/")) {
    if (failShard) throw new Error("offline");
    return new Response(gzipSync(JSON.stringify(rows)), {headers:{"content-type":"application/gzip"}});
  }
  throw new Error("unexpected request " + path);
};
const call = name => worker.fetch(new Request("https://badges.example/badges/" + name + ".svg"));
const body = async name => (await call(name)).text();
const tierResponse = await worker.fetch(new Request("https://badges.example/api/tier/alice"));
assert.equal(tierResponse.status, 200);
assert.equal((await tierResponse.json()).tier, "Diamond");
assert.equal(tierResponse.headers.get("access-control-allow-origin"), "*");
assert.equal((await worker.fetch(new Request("https://badges.example/api/tier/absent"))).status, 404);
assert.equal((await worker.fetch(new Request("https://badges.example/api/tier/bad!"))).status, 400);
assert.ok((await body("alice")).includes("Diamond"));
assert.ok((await body("BOB")).includes("Gold"));
assert.ok((await body("newuser")).includes("No recorded activity"));
assert.ok((await body("absent")).includes("NOT FOUND"));
assert.equal((await call("limited")).status, 503);
assert.equal((await call("bad!")).status, 400);
assert.ok((await body("dependabot")).includes("NOT FOUND"));
failShard = true;
assert.equal((await call("zebra")).status, 503);
for (const [score, name] of [[0,"No recorded activity"],[1,"Bronze"],[9,"Bronze"],[10,"Silver"],
  [49,"Silver"],[50,"Gold"],[199,"Gold"],[200,"Platinum"],[414,"Platinum"],[415,"Diamond"]]) {
  assert.equal(activityTier(score, policy).name, name);
}
assert.equal(activityTier(414, policy).next.name, "Diamond");
assert.equal(activityTier(1, null), null);
console.log("Tier and badge worker checks passed");
