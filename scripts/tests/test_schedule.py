"""Testes da janela de execucao por jogo (nao usa rede)."""

import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))

import generate_ics
from config import GameKey


class ScheduleStateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        generate_ics._state_cache = None
        self.schedule_patch = patch.object(
            generate_ics,
            "get_run_config",
            return_value={
                "cs2_mode": "interval",
                "cs2_interval_min": 60,
                "val_rl_lol_hours": list(range(24)),
            },
        )
        self.state_patch = patch.object(
            generate_ics,
            "STATE_FILE",
            os.path.join(self.tmp.name, "state.json"),
        )
        self.schedule_patch.start()
        self.state_patch.start()

    def tearDown(self):
        self.schedule_patch.stop()
        self.state_patch.stop()
        generate_ics._state_cache = None
        self.tmp.cleanup()

    def test_same_hour_skips_after_mark(self):
        self.assertTrue(generate_ics.should_run_game(GameKey.VAL))
        generate_ics.mark_game_as_run(GameKey.VAL)
        self.assertFalse(generate_ics.should_run_game(GameKey.VAL))


if __name__ == "__main__":
    unittest.main()
