import assert from 'node:assert/strict';
import { achievementBlob, renderAchievementPreview } from './public/achievement-card.js';

const labels = [];
const context = new Proxy({
  createLinearGradient: () => ({ addColorStop() {} }),
  fillText: text => labels.push(text),
}, { get(target, key) { return target[key] || (() => {}); } });
const canvas = {
  style: {}, attributes: {},
  getContext: () => context,
  setAttribute(key, value) { this.attributes[key] = value; },
  toBlob(callback, type) { callback(new Blob(['test'], { type })); },
};
globalThis.document = { createElement: () => canvas };
const achievement = { username: 'octocat', tier: 'Diamond', score: 415, snapshotDate: '2026-12-20' };
const preview = { replaceChildren(value) { this.child = value; } };
renderAchievementPreview(preview, achievement);
assert.equal(preview.child, canvas);
assert.equal(canvas.width, 1200);
assert.equal(canvas.height, 630);
assert.match(canvas.attributes['aria-label'], /Diamond.*octocat/);
assert.ok(labels.includes('DIAMOND'));
assert.equal((await achievementBlob(achievement)).type, 'image/png');
await assert.rejects(achievementBlob({ ...achievement, score: 0 }));
console.log('Achievement card checks passed');
