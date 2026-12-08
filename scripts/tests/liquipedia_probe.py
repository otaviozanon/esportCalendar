"""Probe temporario: Liquipedia direto, sem proxy/API paga."""
import sys
from datetime import datetime, timedelta, timezone

import requests
from bs4 import BeautifulSoup

sys.path.insert(0, "scripts/core")
from config import CS2_TEAMS, GameConfig  # noqa: E402

r = requests.get(
    "https://liquipedia.net/counterstrike/api.php",
    params={"action": "parse", "page": "Liquipedia:Matches", "prop": "text",
            "format": "json", "formatversion": "2"},
    headers={"User-Agent": "EsportCalendar/1.0 (test@example.com)"},
    timeout=40,
)
print(f"status={r.status_code} bytes={len(r.content)}")

soup = BeautifulSoup(r.json()["parse"]["text"], "lxml")
now = datetime.now(timezone.utc).astimezone()
end = now + timedelta(days=7)
rows = []
for c in soup.select(".match-ticker-card"):
    ts = int(c["data-match-timestamp"])
    dt = datetime.fromtimestamp(ts, timezone.utc).astimezone()
    if not (now - timedelta(hours=6) <= dt <= end):
        continue
    teams = [t.select_one(".team-name").get_text(strip=True)
             for t in c.select(".match-ticker-card__opponent")]
    tour = c.select_one(".match-ticker-card-tournament-name")
    rows.append((dt, teams, tour.get_text(strip=True) if tour else ""))

print(f"partidas na semana: {len(rows)}")
for dt, teams, tour in sorted(rows):
    print(f"{dt:%d/%m %H:%M}  {' vs '.join(teams)}  [{tour}]")

br = {GameConfig._normalize(t) for t in CS2_TEAMS}
hits = [(dt, teams, tour) for dt, teams, tour in rows
        if any(GameConfig._normalize(t) in br for t in teams)]
print(f"com time BR: {len(hits)}")
for dt, teams, tour in sorted(hits):
    print(f"  BR {dt:%d/%m %H:%M}  {' vs '.join(teams)}  [{tour}]")
