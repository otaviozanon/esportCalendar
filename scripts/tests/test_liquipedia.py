"""Testes do parser do ticker da Liquipedia (nao usa rede)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))

from scraper import parse_liquipedia_matches

TS = 1796990400  # 2026-12-11T12:00:00Z

CARD = f"""
<div class="match-ticker-card" data-match-timestamp="{TS}">
  <div class="match-ticker-card__opponents">
    <div class="match-ticker-card__opponent">
      <span class="name"><a href="/counterstrike/FURIA"><div class="team-name">FURIA</div></a></span>
    </div>
    <div class="match-ticker-card__opponent">
      <span class="name"><a href="/counterstrike/Team_Spirit"><div class="team-name">Team Spirit</div></a></span>
    </div>
  </div>
  <span class="match-ticker-card-tournament-wrapper">
    <span class="match-ticker-card-tournament-name">
      <a href="/counterstrike/PGL/2026/Singapore#Results">PGL Major Singapore 2026</a>
    </span>
  </span>
</div>
"""

CARD_NO_TS = """
<div class="match-ticker-card">
  <div class="match-ticker-card__opponent"><div class="team-name">X</div></div>
  <div class="match-ticker-card__opponent"><div class="team-name">Y</div></div>
</div>
"""


def build_html(*cards):
    return f"<html><body>{''.join(cards)}</body></html>"


class ParseLiquipediaMatchesTest(unittest.TestCase):
    def test_extracts_match_fields(self):
        matches = parse_liquipedia_matches(build_html(CARD))

        self.assertEqual(len(matches), 1)
        match = matches[0]
        self.assertEqual(match["team1"], "FURIA")
        self.assertEqual(match["team2"], "Team Spirit")
        self.assertEqual(match["tournament"], "PGL Major Singapore 2026")
        self.assertEqual(match["timestamp"], TS)
        self.assertEqual(match["start_utc"].isoformat(), "2026-12-11T12:00:00+00:00")
        self.assertEqual(
            match["url"],
            "https://liquipedia.net/counterstrike/PGL/2026/Singapore#Results",
        )

    def test_card_without_timestamp_is_ignored(self):
        self.assertEqual(parse_liquipedia_matches(build_html(CARD_NO_TS)), [])

    def test_empty_html(self):
        self.assertEqual(parse_liquipedia_matches(""), [])


if __name__ == "__main__":
    unittest.main()
