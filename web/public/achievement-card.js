/** Create an offline PNG from a recorded RealGitRank activity tier. */
function drawAchievement({ username, tier, score, snapshotDate }) {
  const canvas = document.createElement('canvas');
  canvas.width = 1200;
  canvas.height = 630;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('Canvas unavailable');
  const palettes = {
    Bronze: ['#78350f', '#d97706'], Silver: ['#334155', '#cbd5e1'],
    Gold: ['#854d0e', '#facc15'], Platinum: ['#312e81', '#a5b4fc'],
    Diamond: ['#075985', '#67e8f9']
  };
  if (!palettes[tier] || !Number.isSafeInteger(score) || score <= 0) throw new Error('Invalid achievement');
  const [base, light] = palettes[tier];
  const bg = ctx.createLinearGradient(0, 0, 1200, 630);
  bg.addColorStop(0, '#070b16'); bg.addColorStop(0.65, base); bg.addColorStop(1, '#0b1020');
  ctx.fillStyle = bg; ctx.fillRect(0, 0, 1200, 630);
  ctx.strokeStyle = light; ctx.globalAlpha = 0.13; ctx.lineWidth = 1;
  for (let x = -630; x < 1200; x += 36) {
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x + 630, 630); ctx.stroke();
  }
  ctx.globalAlpha = 1;
  ctx.strokeStyle = light; ctx.lineWidth = 3;
  ctx.strokeRect(24, 24, 1152, 582);
  ctx.font = 'bold 25px system-ui, sans-serif'; ctx.fillStyle = light;
  ctx.fillText('REALGITRANK  /  ACTIVITY ACHIEVEMENT', 64, 80);
  // Faceted gem
  const points = [[915,155],[1040,220],[1010,350],[915,445],[820,350],[790,220]];
  function polygon(vertices, color) {
    ctx.beginPath(); ctx.moveTo(...vertices[0]);
    for (const p of vertices.slice(1)) ctx.lineTo(...p);
    ctx.closePath(); ctx.fillStyle = color; ctx.fill();
    ctx.strokeStyle = light; ctx.lineWidth = 2; ctx.stroke();
  }
  polygon(points, base);
  polygon([points[0], points[1], [915,260]], light);
  polygon([points[0], [915,260], points[5]], '#ffffff55');
  polygon([points[5], [915,260], points[3], points[4]], '#ffffff22');
  polygon([[915,260], points[1], points[2], points[3]], '#00000033');
  ctx.fillStyle = '#ffffff'; ctx.font = 'bold 72px system-ui, sans-serif';
  ctx.fillText(tier.toUpperCase(), 64, 210, 690);
  ctx.font = '34px system-ui, sans-serif'; ctx.fillStyle = light;
  ctx.fillText('@' + username, 64, 270, 690);
  ctx.font = 'bold 42px system-ui, sans-serif'; ctx.fillStyle = '#ffffff';
  ctx.fillText(score.toLocaleString('en-US') + ' recorded events', 64, 375, 700);
  ctx.font = '24px system-ui, sans-serif'; ctx.fillStyle = '#e2e8f0';
  ctx.fillText(tier === 'Diamond' ? 'Top ~1% of tracked active accounts' : 'Public GitHub activity · rolling window', 64, 425, 700);
  ctx.fillText('12 complete months + current month', 64, 470, 710);
  ctx.font = '20px system-ui, sans-serif'; ctx.fillStyle = '#cbd5e1';
  ctx.fillText('Snapshot ' + (snapshotDate || 'date unavailable'), 64, 560);
  ctx.textAlign = 'right'; ctx.fillText('realgitrank.bharatdn.com', 1135, 560);
  return canvas;
}

export function renderAchievementPreview(element, achievement) {
  const canvas = drawAchievement(achievement);
  canvas.setAttribute('role', 'img');
  canvas.setAttribute('aria-label', 'RealGitRank ' + achievement.tier + ' achievement for ' + achievement.username);
  canvas.style.cssText = 'display:block;width:100%;height:auto;border-radius:12px';
  element.replaceChildren(canvas);
}

export async function achievementBlob(achievement) {
  const canvas = drawAchievement(achievement);
  return new Promise((resolve, reject) => canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error('PNG unavailable')), 'image/png'));
}

export async function downloadAchievement(achievement) {
  const blob = await achievementBlob(achievement);
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url; link.download = 'realgitrank-' + achievement.username + '.png';
  document.body.appendChild(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function shareAchievement(achievement) {
  const url = 'https://realgitrank.bharatdn.com/profile/?u=' + encodeURIComponent(achievement.username);
  const title = 'RealGitRank ' + achievement.tier;
  if (navigator.share) {
    let files;
    if (navigator.canShare) {
      const blob = await achievementBlob(achievement);
      const file = new File([blob], 'realgitrank-' + achievement.username + '.png', { type: 'image/png' });
      if (navigator.canShare({ files: [file] })) files = [file];
    }
    await navigator.share({ title, text: 'My public activity tier on RealGitRank', url, ...(files ? { files } : {}) });
    return 'Shared';
  }
  if (navigator.clipboard) {
    await navigator.clipboard.writeText(url);
    return 'Profile link copied';
  }
  throw new Error('Sharing unavailable. Copy the profile URL from your address bar.');
}
