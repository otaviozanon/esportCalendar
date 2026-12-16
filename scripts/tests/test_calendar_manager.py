"""Testes das operacoes de calendario (nao usa rede)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))

from icalendar import Calendar, Event

from calendar_manager import remove_events_by_prefix_except_source
from config import SOURCE_MARKER_EGAMERSWORLD, SOURCE_MARKER_LIQUIPEDIA


def add_event(cal, summary, description):
    ev = Event()
    ev.add("summary", summary)
    ev.add("description", description)
    cal.add_component(ev)


class RemoveFallbackEventsTest(unittest.TestCase):
    def test_removes_only_other_source_with_same_prefix(self):
        cal = Calendar()
        add_event(cal, "[CS2] A vs B", SOURCE_MARKER_LIQUIPEDIA)
        add_event(cal, "[CS2] B vs A", SOURCE_MARKER_EGAMERSWORLD)
        add_event(cal, "[V] B vs A", SOURCE_MARKER_EGAMERSWORLD)

        removed = remove_events_by_prefix_except_source(
            cal, "[CS2] ", SOURCE_MARKER_LIQUIPEDIA
        )

        self.assertEqual(removed, 1)
        summaries = [str(c.get("summary")) for c in cal.walk("VEVENT")]
        self.assertEqual(summaries, ["[CS2] A vs B", "[V] B vs A"])


if __name__ == "__main__":
    unittest.main()
