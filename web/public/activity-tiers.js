/** Interpret the tier policy published with a daily snapshot. */
export function activityTier(score, policy) {
  if (!Number.isSafeInteger(score) || score < 0 || !policy ||
      policy.version !== 'activity-tiers-v1' || !Array.isArray(policy.minimums)) return null;
  if (score === 0) return { name: 'No recorded activity', next: policy.minimums.find(t => t.score === 1) || null };
  const levels = policy.minimums.filter(t => typeof t.name === 'string' &&
    Number.isSafeInteger(t.score) && t.score > 0).sort((a, b) => a.score - b.score);
  if (!levels.length || levels[0].score !== 1) return null;
  const cutoff = policy.diamond_cutoff;
  if (Number.isSafeInteger(cutoff) && cutoff > 0 && score >= cutoff) {
    return { name: 'Diamond', next: null };
  }
  let current = levels[0];
  for (const level of levels) if (score >= level.score) current = level;
  const next = levels.find(t => t.score > score);
  const diamond = Number.isSafeInteger(cutoff) && cutoff > score
    ? { name: 'Diamond', score: cutoff } : null;
  const goal = next && diamond ? (next.score < diamond.score ? next : diamond) : next || diamond;
  return { name: current.name, next: goal || null };
}
