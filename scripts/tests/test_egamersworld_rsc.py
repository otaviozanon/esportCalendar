"""Testes do parser RSC do egamersworld (nao usa rede)."""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))

from scraper import parse_egamersworld_matches


ITEM = (
    '{"away_team":{"name":"MIBR"},'
    '"home_team":{"name":"Nemiga Gaming"},'
    '"slug":"nemiga-gaming-vs-mibr-GSsWSINs3",'
    '"start_date":"2026-12-01T06:00:00.000Z",'
    '"status":"upcoming",'
    '"tournament":{"_id":"EkelrEtLNEx","title":"PGL Major Singapore 2026 Stage 2"}}'
)


def build_html(*payloads):
    chunks = "".join(
        f'<script>self.__next_f.push([1,"{json.dumps(p)[1:-1]}"])</script>'
        for p in payloads
    )
    return f"<html><body>{chunks}</body></html>"


class ParseEgamersworldMatchesTest(unittest.TestCase):
    def test_extracts_match_fields(self):
        matches = parse_egamersworld_matches(build_html(ITEM))

        self.assertEqual(len(matches), 1)
        match = matches[0]
        self.assertEqual(match["home"], "Nemiga Gaming")
        self.assertEqual(match["away"], "MIBR")
        self.assertEqual(match["tournament"], "PGL Major Singapore 2026 Stage 2")
        self.assertEqual(match["tournament_id"], "EkelrEtLNEx")
        self.assertEqual(match["start_utc"].isoformat(), "2026-12-01T06:00:00+00:00")

    def test_dedupes_repeated_payload(self):
        matches = parse_egamersworld_matches(build_html(ITEM, ITEM))
        self.assertEqual(len(matches), 1)

    def test_empty_html(self):
        self.assertEqual(parse_egamersworld_matches(""), [])


if __name__ == "__main__":
    unittest.main()
