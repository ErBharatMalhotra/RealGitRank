import fs from 'node:fs';
import path from 'node:path';
import type { APIRoute } from 'astro';
import { facetSlugs } from '../../../../data/facetSlug.js';

// The board's country and language filters need every listed user of a value,
// and those users sit anywhere in the ranked 50,000 rather than on one page of
// 250. This endpoint writes one file per value at build time, so selecting a
// country fetches the ~455 rows that belong to it instead of the whole board.
//
// Only fields the leaderboard table renders are published: data/leaderboard.json
// also carries internal per-account classification, which must never ship.
const FIELDS = [
  'username', 'rank', 'rank_score', 'total_pushes', 'merged_prs',
  'commits_1y', 'contributions_1y', 'country', 'primary_language',
  'avatar_url', 'rank_delta',
];
const FOLLOWER_TIERS: Array<[number, string]> = [
  [500, '500+'], [300, '300-499'], [200, '200-299'],
  [100, '100-199'], [50, '50-99'], [1, '1-49'],
];

function followerTier(followers: unknown): string {
  const count = Number(followers);
  if (followers === null || followers === undefined || !Number.isFinite(count)) return 'unknown';
  if (count <= 0) return '0';
  for (const [floor, label] of FOLLOWER_TIERS) {
    if (count >= floor) return label;
  }
  return '1-49';
}

function facetRow(user: Record<string, unknown>) {
  const row: Record<string, unknown> = {};
  for (const field of FIELDS) {
    if (user[field] !== undefined) row[field] = user[field];
  }
  row.follower_tier = followerTier(user.followers);
  return row;
}

const pick = (user: Record<string, unknown>, kind: string): string => {
  const value = kind === 'country' ? user.country : user.primary_language;
  // "Unknown" is the absence of enrichment, not a language to list.
  return typeof value === 'string' && value && value !== 'Unknown' ? value : '';
};

let cache: Array<Record<string, unknown>> | null = null;

function listedRows() {
  if (cache) return cache;
  const file = path.resolve(process.cwd(), '..', 'data', 'leaderboard.json');
  const raw = JSON.parse(fs.readFileSync(file, 'utf-8'));
  const best = new Map<string, Record<string, unknown>>();
  for (const user of raw) {
    const name = String(user?.username || '');
    if (!name) continue;
    const key = name.toLowerCase();
    const rank = Number(user.rank) || 0;
    const current = best.get(key);
    if (!current || rank < (Number(current.rank) || Number.MAX_SAFE_INTEGER)) best.set(key, user);
  }
  cache = [...best.values()].sort((a, b) => (Number(a.rank) || 0) - (Number(b.rank) || 0));
  return cache;
}

export function getStaticPaths() {
  const rows = listedRows();
  const values: Record<string, Set<string>> = { country: new Set(), language: new Set() };
  for (const user of rows) {
    for (const kind of ['country', 'language']) {
      const value = pick(user, kind);
      if (value) values[kind].add(value);
    }
  }
  const paths: Array<{ params: { kind: string; slug: string } }> = [];
  for (const kind of ['country', 'language']) {
    for (const slug of facetSlugs([...values[kind]]).values()) {
      paths.push({ params: { kind, slug } });
    }
  }
  return paths;
}

export const GET: APIRoute = ({ params }) => {
  const kind = params.kind === 'language' ? 'language' : 'country';
  const slug = String(params.slug || '');
  const rows = listedRows();
  const values = [...new Set(rows.map((user) => pick(user, kind)).filter(Boolean))];
  const name = [...facetSlugs(values).entries()].find(([, value]) => value === slug)?.[0];
  const body = name ? rows.filter((user) => pick(user, kind) === name).map(facetRow) : [];
  return new Response(JSON.stringify(body), {
    headers: { 'content-type': 'application/json; charset=utf-8' },
  });
};
