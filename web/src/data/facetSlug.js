// One slug per country/language filter value, shared by the build-time facet
// files (src/pages/data/facet) and the dropdowns that request them, so a
// selection can never point at a file that was not written.
//
// The same base rule would collide for languages that differ only in symbols
// ("C", "C++", "C#" all become "c"), so duplicates are numbered in sorted order
// and every caller derives the same map from the same value list.
export function facetSlugs(values) {
  const base = (value) => String(value).toLowerCase()
    .replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'other';
  const seen = new Map();
  const slugs = new Map();
  for (const value of [...new Set(values)].sort()) {
    const stem = base(value);
    const count = (seen.get(stem) || 0) + 1;
    seen.set(stem, count);
    slugs.set(value, count === 1 ? stem : `${stem}-${count}`);
  }
  return slugs;
}
