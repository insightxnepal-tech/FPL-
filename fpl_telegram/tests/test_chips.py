"""Tests for chip recommendation helpers."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from fpl_telegram.analysis import GameweekContext, PlayerSnapshot
from fpl_telegram.chips import detect_special_gameweeks, recommend_chips


class ChipTests(unittest.TestCase):
    def test_early_season_holds_chips(self) -> None:
        ctx = GameweekContext(
            finished_event_id=None,
            upcoming_event_id=1,
            upcoming_deadline=datetime(2026, 8, 21, 17, 30, tzinfo=timezone.utc),
            finished_name="N/A",
            upcoming_name="GW1",
        )
        haaland = PlayerSnapshot(
            id=1,
            name="Haaland",
            team_name="Man City",
            team_short="MCI",
            team_id=1,
            position="FWD",
            element_type=4,
            gw_points=0,
            form=0.0,
            ep_next=4.0,
            now_cost=15.5,
            points_per_game=0.0,
            value_ppm=0.0,
            transfers_in_event=0,
            selected_by_percent=70.0,
            next_fdr=3.0,
            next_fixture="vs BOU (H)",
        )
        elements = [
            {
                "id": 1,
                "web_name": "Haaland",
                "team": 1,
                "element_type": 4,
                "status": "a",
                "ep_next": "4.0",
                "form": "0.0",
                "now_cost": 155,
                "points_per_game": "0.0",
                "transfers_in_event": 0,
                "selected_by_percent": "70.0",
            }
        ]
        teams = {1: {"id": 1, "name": "Man City", "short_name": "MCI"}}
        advice = recommend_chips(
            ctx,
            events=[{"id": 1}, {"id": 2}],
            fixtures=[
                {
                    "event": 1,
                    "team_h": 1,
                    "team_a": 2,
                    "team_h_difficulty": 3,
                    "team_a_difficulty": 4,
                }
            ],
            transfer_targets=[haaland],
            elements=elements,
            teams=teams,
            fdr_by_team={1: (3.0, "vs BOU (H)")},
        )
        by_chip = {a.chip: a for a in advice}
        self.assertEqual(by_chip["TC"].verdict, "HOLD")
        self.assertEqual(by_chip["BB"].verdict, "HOLD")
        self.assertEqual(by_chip["FH"].verdict, "HOLD")
        self.assertEqual(by_chip["WC"].verdict, "HOLD")

    def test_detect_dgw(self) -> None:
        fixtures = [
            {"event": 10, "team_h": 1, "team_a": 2},
            {"event": 10, "team_h": 1, "team_a": 3},  # team 1 plays twice
            {"event": 10, "team_h": 4, "team_a": 5},
        ]
        events = [{"id": 10}, {"id": 11}]
        special = detect_special_gameweeks(fixtures, events, from_event_id=10)
        self.assertTrue(special["dgw_events"])
        self.assertEqual(special["dgw_events"][0]["event_id"], 10)


if __name__ == "__main__":
    unittest.main()
