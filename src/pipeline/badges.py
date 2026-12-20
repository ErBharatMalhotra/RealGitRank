"""RealGitRank badge SVG generator — polished, professional badges."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.makedirs("web/public/badges", exist_ok=True)

from activity_tiers import tier_name

try:
    with open("data/status.json", encoding="utf-8") as f:
        tier_policy = json.load(f).get("activity_tiers")
except (OSError, ValueError):
    tier_policy = None

with open("data/leaderboard.json", encoding="utf-8") as f:
    lb = json.load(f)


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def badge_svg(username, score=None, rank=None, verified=False, unranked=False):
    if unranked:
        left_color = "#475569"
        right_color = "#334155"
        title = "RealGitRank"
        value = "—"
        sub = "Check your profile"
        accent = "#94a3b8"
    else:
        if verified:
            left_color = "#065f46"
            right_color = "#047857"
            accent = "#34d399"
        else:
            left_color = "#1e3a8a"
            right_color = "#1e40af"
            accent = "#60a5fa"
        title = "RealGitRank"
        value = f"{score:.0f}" if score is not None else "—"
        sub = f"@{username}"
        rank_text = f"#{rank}" if rank else "—"

    tier = tier_name(score, tier_policy) if not unranked else None
    palettes = {
        "Bronze": ("#78350f", "#92400e"), "Silver": ("#334155", "#475569"),
        "Gold": ("#854d0e", "#a16207"), "Platinum": ("#4338ca", "#4f46e5"),
        "Diamond": ("#075985", "#0369a1"),
    }
    if tier in palettes:
        left_color, right_color = palettes[tier]
    seal = ""
    if verified and not unranked:
        seal = f'<g transform="translate(188,12)"><circle r="8" fill="#fbbf24"/><text y="4" text-anchor="middle" font-size="11" font-weight="900" fill="#78350f">✓</text></g>'

    # Rank lives on the left caption line: the old overlay sat on top of the score box.
    # Score v3 is an absolute count of public activity events over 12 months.
    sub_label = "" if unranked else "12-mo activity"
    if tier:
        sub_label = tier
    elif not unranked and rank:
        sub_label = f"{sub_label} · {rank_text}"
    headline = tier or sub
    if tier:
        sub_label = sub
    rank_badge = ""

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="220" height="64" viewBox="0 0 220 64">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{left_color}"/>
      <stop offset="100%" stop-color="{right_color}"/>
    </linearGradient>
    <filter id="shadow"><feDropShadow dx="0" dy="3" stdDeviation="3" flood-opacity="0.3"/></filter>
  </defs>
  <rect width="220" height="64" rx="10" fill="url(#bg)" filter="url(#shadow)"/>
  <!-- Left: brand + username -->
  <text x="14" y="18" font-family="Segoe UI,Arial,sans-serif" font-size="10" font-weight="700" fill="#ffffff" opacity="0.75" letter-spacing="1">REALGITRANK</text>
  <text x="14" y="40" font-family="Segoe UI,Arial,sans-serif" font-size="15" font-weight="800" fill="#ffffff">{esc(headline)}</text>
  <text x="14" y="56" font-family="Segoe UI,Arial,sans-serif" font-size="9" fill="#ffffff" opacity="0.7">{esc(sub_label)}</text>
  <!-- Right: score -->
  <rect x="150" y="8" width="58" height="48" rx="6" fill="#ffffff" opacity="0.12"/>
  <text x="179" y="34" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-size="22" font-weight="900" fill="#ffffff">{esc(value)}</text>
  <text x="179" y="48" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-size="8" font-weight="600" fill="#ffffff" opacity="0.8">ACTIVITY</text>
  {seal}
  {rank_badge}
</svg>'''


# Generate badges ONLY for top 1000 globally (hybrid scalability)
# Rest use default.svg (unranked) — keeps repo size manageable.
# Remove badges for users who dropped out so no stale rank stays public.
for name in os.listdir("web/public/badges"):
    if name.endswith(".svg") and name not in ("default.svg", "_unranked.svg"):
        os.remove(os.path.join("web/public/badges", name))

top_users = sorted(lb, key=lambda x: x["rank"])[:1000]
for u in top_users:
    # Badges state a score and rank only; no per-account classification is drawn.
    svg = badge_svg(u["username"], u["rank_score"], u["rank"])
    with open(f"web/public/badges/{u['username']}.svg", "w", encoding="utf-8") as f:
        f.write(svg)

# Generic unranked badge template
unranked_svg = badge_svg("your-username", unranked=True)
with open("web/public/badges/_unranked.svg", "w", encoding="utf-8") as f:
    f.write(unranked_svg)
with open("web/public/badges/default.svg", "w", encoding="utf-8") as f:
    f.write(unranked_svg)

print(f"Generated {len(top_users)} ranked badges + unranked template")