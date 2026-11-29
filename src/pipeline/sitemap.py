"""Generate sitemap.xml for RealGitRank (top profiles + countries)."""
import json, os

with open("data/leaderboard.json") as f:
    lb = json.load(f)

countries = sorted(set(u["country"] for u in lb if u.get("country")))

# GitHub Pages serves these routes with a trailing slash and 301s the bare path.
# A sitemap full of redirects wastes crawl budget, so every URL is final-form.
urls = [
    "https://realgitrank.bharatdn.com/",
    "https://realgitrank.bharatdn.com/methodology/",
    "https://realgitrank.bharatdn.com/badges/",
    "https://realgitrank.bharatdn.com/countries/",
    "https://realgitrank.bharatdn.com/status/",
    "https://realgitrank.bharatdn.com/movers/",
]
for u in lb[:1000]:
    urls.append(f"https://realgitrank.bharatdn.com/profile/{u['username']}/")
for c in countries:
    urls.append(f"https://realgitrank.bharatdn.com/country/{c.lower().replace(' ', '-')}/")

# Language pages exist only where at least 50 ranked developers share the
# language, so every URL in the sitemap resolves to real content.
MIN_LANGUAGE_USERS = 50

def slug(value):
    import re
    return re.sub(r'^-|-$', '', re.sub(r'[^a-z0-9]+', '-', str(value).lower()))

language_counts = {}
for u in lb:
    language = u.get("primary_language")
    if language and language != "Unknown":
        language_counts[language] = language_counts.get(language, 0) + 1
for language, count in sorted(language_counts.items()):
    if count >= MIN_LANGUAGE_USERS:
        urls.append(f"https://realgitrank.bharatdn.com/language/{slug(language)}/")

# Country x language pages exist only with real depth (>= 25 listed developers),
# matching web/src/pages/country/[country]/[language].astro.
MIN_COMBO_USERS = 25
combo_counts = {}
for u in lb:
    country = u.get("country")
    language = u.get("primary_language")
    if country and language and language != "Unknown":
        key = (country, language)
        combo_counts[key] = combo_counts.get(key, 0) + 1
for (country, language), count in sorted(combo_counts.items()):
    if count >= MIN_COMBO_USERS:
        urls.append(
            f"https://realgitrank.bharatdn.com/country/{slug(country)}/{slug(language)}/"
        )

lastmod = ""
try:
    with open("data/status.json") as f:
        lastmod = str(json.load(f).get("last_run_utc") or "")[:10]
except (OSError, ValueError):
    lastmod = ""

xml = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
for u in urls:
    modified = f"<lastmod>{lastmod}</lastmod>" if lastmod else ""
    xml += f"  <url><loc>{u}</loc>{modified}<changefreq>weekly</changefreq><priority>0.7</priority></url>\n"
xml += "</urlset>\n"

os.makedirs("web/public", exist_ok=True)
with open("web/public/sitemap.xml", "w", encoding="utf-8") as f:
    f.write(xml)
print(f"Sitemap: {len(urls)} URLs")