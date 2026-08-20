"""Lightweight smoke tests for analysis helpers (no network)."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from fpl_telegram.analysis import (
    build_upcoming_fdr,
    extract_gw_points,
    recommend_transfers,
    resolve_gameweek_context,
    score_transfer_target,
    top_performers,
)
from fpl_telegram.telegram_bot import format_summary_html
from fpl_telegram.analysis import WeeklySummary, GameweekContext, PlayerSnapshot


class ResolveGameweekTests(unittest.TestCase):
    def test_finished_and_upcoming(self) -> None:
        events = [
            {
                "id": 1,
                "finished": True,
                "data_checked": True,
                "deadline_time": "2025-08-01T17:30:00Z",
            },
            {
                "id": 2,
                "finished": False,
                "is_next": True,
                "deadline_time": "2025-08-08T17:30:00Z",
            },
        ]
        ctx = resolve_gameweek_context(events)
        self.assertEqual(ctx.finished_event_id, 1)
        self.assertEqual(ctx.upcoming_event_id, 2)
        self.assertIsNotNone(ctx.upcoming_deadline)
        self.assertEqual(ctx.upcoming_deadline.tzinfo, timezone.utc)


class ScoringTests(unittest.TestCase):
    def test_extract_points(self) -> None:
        live = {"elements": [{"id": 10, "stats": {"total_points": 12}}]}
        self.assertEqual(extract_gw_points(live)[10], 12)

    def test_top_performers(self) -> None:
        teams = [{"id": 1, "name": "Arsenal", "short_name": "ARS"}]
        elements = [
            {
                "id": 1,
                "web_name": "Saka",
                "team": 1,
                "element_type": 3,
                "now_cost": 100,
                "form": "8.0",
                "points_per_game": "7.5",
                "transfers_in_event": 1000,
                "selected_by_percent": "40.0",
                "status": "a",
            },
            {
                "id": 2,
                "web_name": "Saliba",
                "team": 1,
                "element_type": 2,
                "now_cost": 60,
                "form": "6.0",
                "points_per_game": "5.0",
                "transfers_in_event": 500,
                "selected_by_percent": "30.0",
                "status": "a",
            },
        ]
        top, by_pos, dream = top_performers(
            elements, {1: teams[0]}, {1: 15, 2: 9}
        )
        self.assertEqual(top.name, "Saka")
        self.assertEqual(by_pos["MID"].name, "Saka")
        self.assertEqual(by_pos["DEF"].name, "Saliba")
        self.assertTrue(dream)

    def test_fdr_and_transfers(self) -> None:
        teams = {
            1: {"id": 1, "name": "Arsenal", "short_name": "ARS"},
            2: {"id": 2, "name": "Chelsea", "short_name": "CHE"},
        }
        fixtures = [
            {
                "event": 3,
                "team_h": 1,
                "team_a": 2,
                "team_h_difficulty": 2,
                "team_a_difficulty": 4,
            }
        ]
        fdr = build_upcoming_fdr(fixtures, 3, teams)
        self.assertEqual(fdr[1][0], 2.0)
        self.assertIn("CHE", fdr[1][1])

        elements = [
            {
                "id": 1,
                "web_name": "Saka",
                "team": 1,
                "element_type": 3,
                "now_cost": 100,
                "form": "9.0",
                "ep_next": "8.5",
                "points_per_game": "8.0",
                "transfers_in_event": 50000,
                "selected_by_percent": "45.0",
                "status": "a",
            },
            {
                "id": 2,
                "web_name": "Palmer",
                "team": 2,
                "element_type": 3,
                "now_cost": 105,
                "form": "4.0",
                "ep_next": "4.0",
                "points_per_game": "4.0",
                "transfers_in_event": 100,
                "selected_by_percent": "20.0",
                "status": "a",
            },
        ]
        recs = recommend_transfers(elements, teams, fdr, limit=2)
        self.assertEqual(recs[0].name, "Saka")
        self.assertGreater(score_transfer_target(recs[0]), score_transfer_target(recs[1]))

    def test_preseason_uses_ep_next(self) -> None:
        teams = {1: {"id": 1, "name": "Arsenal", "short_name": "ARS"}}
        elements = [
            {
                "id": 1,
                "web_name": "Haaland",
                "team": 1,
                "element_type": 4,
                "now_cost": 140,
                "form": "0.0",
                "ep_next": "6.5",
                "points_per_game": "0.0",
                "transfers_in_event": 0,
                "selected_by_percent": "60.0",
                "status": "a",
            }
        ]
        recs = recommend_transfers(elements, teams, {1: (2.0, "vs CHE (H)")}, limit=1)
        self.assertEqual(len(recs), 1)
        self.assertGreater(score_transfer_target(recs[0]), 0)

    def test_format_html(self) -> None:
        player = PlayerSnapshot(
            id=1,
            name="Saka",
            team_name="Arsenal",
            team_short="ARS",
            team_id=1,
            position="MID",
            element_type=3,
            gw_points=12,
            form=8.0,
            ep_next=7.5,
            now_cost=10.0,
            points_per_game=7.5,
            value_ppm=0.75,
            transfers_in_event=1000,
            selected_by_percent=40.0,
            next_fdr=2.0,
            next_fixture="vs CHE (H)",
        )
        summary = WeeklySummary(
            context=GameweekContext(
                finished_event_id=1,
                upcoming_event_id=2,
                upcoming_deadline=datetime(2025, 8, 20, 17, 30, tzinfo=timezone.utc),
                finished_name="GW1",
                upcoming_name="GW2",
            ),
            top_scorer=player,
            top_by_position={"MID": player},
            dream_team=[player],
            transfer_targets=[player],
        )
        html = format_summary_html(summary)
        self.assertIn("Saka", html)
        self.assertIn("Top Transfer Recommendations", html)
        self.assertIn("Next Gameweek Deadline", html)
        self.assertIn("Chip Suggestions", html)


if __name__ == "__main__":
    unittest.main()
