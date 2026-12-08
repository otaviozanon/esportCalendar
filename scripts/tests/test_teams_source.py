"""Testes da fonte unica de times (scripts/data/teams.json). Nao usa rede."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))

from config import (
    CS2_TEAMS,
    CS2_EXCLUSIONS,
    VALORANT_TEAMS,
    ROCKET_LEAGUE_TEAMS,
    LOL_TEAMS,
)

GAME_TEAMS = {
    "cs2": CS2_TEAMS,
    "valorant": VALORANT_TEAMS,
    "rocket": ROCKET_LEAGUE_TEAMS,
    "lol": LOL_TEAMS,
}


class TeamsSourceTest(unittest.TestCase):
    def test_every_game_has_teams(self):
        for game, teams in GAME_TEAMS.items():
            self.assertTrue(teams, f"{game} sem times em teams.json")
            self.assertTrue(all(t.strip() for t in teams), f"{game} tem nome vazio")

    def test_exclusions_are_not_followed_teams(self):
        overlap = CS2_TEAMS & CS2_EXCLUSIONS
        self.assertEqual(overlap, set(), f"time seguido e excluido ao mesmo tempo: {overlap}")


if __name__ == "__main__":
    unittest.main()
