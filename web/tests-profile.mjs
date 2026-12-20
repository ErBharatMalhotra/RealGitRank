import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { runInNewContext } from 'node:vm';
import { gzipSync } from 'node:zlib';
import { activityTier } from './public/activity-tiers.js';

const source = await readFile(new URL('./src/pages/profile/index.astro', import.meta.url), 'utf8');
const script = source.match(/<script is:inline type="module">([\s\S]*?)<\/script>/)[1]
  .replace(/import \{[^}]+\} from "\/[^\"]+";/g, '');
const policy = {version:'activity-tiers-v1', minimums:[
  {name:'Bronze',score:1},{name:'Silver',score:10},{name:'Gold',score:50},{name:'Platinum',score:200}
], diamond_cutoff:415};
async function render(username, options = {}) {
  const content = {innerHTML:''};
  const location = {search:'?u=' + encodeURIComponent(username), replace: value => { location.redirect = value; }};
  const fetch = async url => {
    const path = String(url);
    if (path === '/data/status.json') return Response.json({activity_tiers:policy,last_run_utc:'2026-11-28T00:00:00Z'});
    if (path === '/data/search/index.json') return Response.json({buckets:['al','ne','li','bo']});
    if (path.includes('/data/search/') && path.endsWith('.json.gz') && !path.includes('/detail/')) {
      if (options.shardFailure) throw new Error('offline');
      const rows = path.endsWith('/al.json.gz') ? [['alice',1,415,'ranked',0]] : [];
      return new Response(gzipSync(JSON.stringify(rows)));
    }
    if (path.startsWith('https://api.github.com/users/')) {
      if (options.rateLimit) return new Response('',{status:403});
      if (username === 'newuser') return Response.json({login:username,type:'User'});
      if (username === 'bob') return Response.json({login:username,type:'Bot'});
      return new Response('',{status:404});
    }
    return new Response('',{status:404});
  };
  runInNewContext(script, {activityTier, downloadAchievement:()=>{}, shareAchievement:()=>{}, URLSearchParams, Response, DecompressionStream, fetch,
    location, document:{getElementById:()=>content,addEventListener:()=>{}}, setTimeout, console});
  for (let i=0; i<100 && !content.innerHTML && !location.redirect; i++) {
    await new Promise(resolve => setTimeout(resolve, 5));
  }
  return content.innerHTML;
}
assert.match(await render('alice'), /Diamond/);
assert.match(await render('newuser'), /No recorded activity/);
assert.match(await render('bob'), /Account excluded/);
assert.match(await render('missing'), /User not found/);
assert.match(await render('limited', {rateLimit:true}), /Profile unavailable/);
assert.match(await render('newuser', {shardFailure:true}), /Profile unavailable/);
console.log('Profile lookup checks passed');
