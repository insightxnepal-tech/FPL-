"""Analysis helpers: top GW performers and transfer recommendations."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

POSITION_MAP = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}
OUTFIELD_POSITIONS = {2, 3, 4}  # DEF, MID, FWD


@dataclass
class PlayerSnapshot:
    id: int
    name: str
    team_name: str
    team_short: str
    team_id: int
    position: str
    element_type: int
    gw_points: int
    form: float
    ep_next: float  # FPL expected points for next GW
    now_cost: float  # in £m
    points_per_game: float
    value_ppm: float  # PPG / cost
    transfers_in_event: int
    selected_by_percent: float
    next_fdr: float | None
    next_fixture: str | None


@dataclass
class GameweekContext:
    finished_event_id: int | None
    upcoming_event_id: int | None
    upcoming_deadline: datetime | None
    finished_name: str
    upcoming_name: str


@dataclass
class WeeklySummary:
    context: GameweekContext
    top_scorer: PlayerSnapshot | None
    top_by_position: dict[str, PlayerSnapshot]
    dream_team: list[PlayerSnapshot]
    transfer_targets: list[PlayerSnapshot]
    chip_advice: list | None = None


def _parse_deadline(raw: str | None) -> datetime | None:
    if not raw:
        return None
    # FPL returns e.g. "2025-08-15T17:30:00Z"
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        logger.warning("Could not parse deadline: %s", raw)
        return None


def resolve_gameweek_context(events: list[dict[str, Any]]) -> GameweekContext:
    """
    Determine the most recently finished GW and the next upcoming GW/deadline.

    Preference order for finished:
      1. Highest event id with finished=True (or data_checked=True)
      2. Fallback: current event if it has started but is not finished yet → previous id
    """
    finished = [
        e
        for e in events
        if e.get("finished") or e.get("data_checked")
    ]
    finished_sorted = sorted(finished, key=lambda e: e["id"], reverse=True)
    finished_event = finished_sorted[0] if finished_sorted else None

    upcoming = next(
        (
            e
            for e in sorted(events, key=lambda e: e["id"])
            if not e.get("finished") and e.get("deadline_time")
        ),
        None,
    )

    # If no unfinished event, use is_next / is_current flags
    if upcoming is None:
        upcoming = next((e for e in events if e.get("is_next")), None)
    if upcoming is None:
        upcoming = next((e for e in events if e.get("is_current") and not e.get("finished")), None)

    return GameweekContext(
        finished_event_id=finished_event["id"] if finished_event else None,
        upcoming_event_id=upcoming["id"] if upcoming else None,
        upcoming_deadline=_parse_deadline(upcoming.get("deadline_time") if upcoming else None),
        finished_name=f"GW{finished_event['id']}" if finished_event else "N/A",
        upcoming_name=f"GW{upcoming['id']}" if upcoming else "N/A",
    )


def _team_lookup(teams: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    return {t["id"]: t for t in teams}


def _build_player(
    element: dict[str, Any],
    teams: dict[int, dict[str, Any]],
    gw_points: int = 0,
    next_fdr: float | None = None,
    next_fixture: str | None = None,
) -> PlayerSnapshot:
    team = teams.get(element["team"], {})
    cost = element.get("now_cost", 0) / 10.0
    ppg = float(element.get("points_per_game") or 0)
    form = float(element.get("form") or 0)
    ep_next = float(element.get("ep_next") or 0)
    # Prefer recent PPG for value; fall back to ep_next/cost pre-season
    value_basis = ppg if ppg > 0 else ep_next
    value_ppm = (value_basis / cost) if cost else 0.0
    try:
        ownership = float(element.get("selected_by_percent") or 0)
    except (TypeError, ValueError):
        ownership = 0.0

    return PlayerSnapshot(
        id=element["id"],
        name=element.get("web_name") or element.get("second_name") or "Unknown",
        team_name=team.get("name", "?"),
        team_short=team.get("short_name", "?"),
        team_id=element["team"],
        position=POSITION_MAP.get(element.get("element_type"), "?"),
        element_type=element.get("element_type", 0),
        gw_points=gw_points,
        form=form,
        ep_next=ep_next,
        now_cost=cost,
        points_per_game=ppg,
        value_ppm=round(value_ppm, 3),
        transfers_in_event=int(element.get("transfers_in_event") or 0),
        selected_by_percent=ownership,
        next_fdr=next_fdr,
        next_fixture=next_fixture,
    )


def extract_gw_points(live_payload: dict[str, Any]) -> dict[int, int]:
    """Map element_id → total points in the live event response."""
    points: dict[int, int] = {}
    for entry in live_payload.get("elements", []):
        stats = entry.get("stats") or {}
        points[entry["id"]] = int(stats.get("total_points") or 0)
    return points


def build_upcoming_fdr(
    fixtures: list[dict[str, Any]],
    upcoming_event_id: int | None,
    teams: dict[int, dict[str, Any]],
) -> dict[int, tuple[float, str]]:
    """
    For each team, return (average FDR for next GW, human-readable fixture string).

    FDR uses difficulty from the team's perspective:
      - home: team_h_difficulty
      - away: team_a_difficulty
    Lower is easier.
    """
    if upcoming_event_id is None:
        return {}

    by_team: dict[int, list[tuple[float, str]]] = {}
    for fix in fixtures:
        if fix.get("event") != upcoming_event_id:
            continue
        home_id = fix.get("team_h")
        away_id = fix.get("team_a")
        if home_id is None or away_id is None:
            continue

        home_name = teams.get(home_id, {}).get("short_name", "?")
        away_name = teams.get(away_id, {}).get("short_name", "?")
        h_diff = float(fix.get("team_h_difficulty") or 3)
        a_diff = float(fix.get("team_a_difficulty") or 3)

        by_team.setdefault(home_id, []).append((h_diff, f"vs {away_name} (H)"))
        by_team.setdefault(away_id, []).append((a_diff, f"@ {home_name} (A)"))

    result: dict[int, tuple[float, str]] = {}
    for team_id, items in by_team.items():
        avg = sum(d for d, _ in items) / len(items)
        label = " / ".join(label for _, label in items)
        result[team_id] = (round(avg, 2), label)
    return result


def top_performers(
    elements: list[dict[str, Any]],
    teams: dict[int, dict[str, Any]],
    gw_points: dict[int, int],
) -> tuple[PlayerSnapshot | None, dict[str, PlayerSnapshot], list[PlayerSnapshot]]:
    """
    Identify Dream Team-style top scorers from the finished GW.

    Returns (overall top scorer, best per outfield position + GKP, top 11 by points).
    """
    players: list[PlayerSnapshot] = []
    for el in elements:
        if not el.get("status") or el.get("status") == "u":
            # skip unavailable / unregistered if status missing; keep 'a','d','i','s','n'
            pass
        pts = gw_points.get(el["id"], 0)
        if pts <= 0 and el.get("element_type") not in POSITION_MAP:
            continue
        players.append(_build_player(el, teams, gw_points=pts))

    scored = [p for p in players if p.gw_points > 0]
    scored.sort(key=lambda p: (p.gw_points, p.form), reverse=True)

    top_scorer = scored[0] if scored else None

    top_by_position: dict[str, PlayerSnapshot] = {}
    for pos in ("GKP", "DEF", "MID", "FWD"):
        candidates = [p for p in scored if p.position == pos]
        if candidates:
            top_by_position[pos] = candidates[0]

    # Simple dream team: best GKP + top DEFs/MIDs/FWDs by points (3-5-2 shape)
    dream: list[PlayerSnapshot] = []
    if "GKP" in top_by_position:
        dream.append(top_by_position["GKP"])
    for pos, n in (("DEF", 5), ("MID", 5), ("FWD", 3)):
        dream.extend([p for p in scored if p.position == pos][:n])
    # Trim to 11 unique
    seen: set[int] = set()
    dream_team: list[PlayerSnapshot] = []
    for p in dream:
        if p.id in seen:
            continue
        seen.add(p.id)
        dream_team.append(p)
        if len(dream_team) >= 11:
            break

    return top_scorer, top_by_position, dream_team


def score_transfer_target(player: PlayerSnapshot) -> float:
    """
    Composite score for transfer recommendations.

    Weights:
      - form / expected points (40%) — uses form when available, else ep_next
      - value / points per million (25%)
      - net transfers in momentum (20%) — log-scaled via transfers_in_event
      - favorable FDR (15%) — inverted (lower FDR → higher score)
    """
    import math

    # Early season: form is often 0 — lean on FPL's own ep_next projection
    using_projection = player.form <= 0
    form_score = player.form if not using_projection else player.ep_next

    if using_projection:
        # Absolute projected points matter more than £/m early on
        value_score = player.ep_next * 1.2
    else:
        value_score = player.value_ppm * 10  # scale PPG/£m into similar range

    transfer_score = math.log1p(max(player.transfers_in_event, 0))  # dampen huge numbers

    if player.next_fdr is None:
        fdr_score = 3.0  # neutral
    else:
        # FDR 2 → 5 pts, FDR 5 → 0 pts
        fdr_score = max(0.0, 6.0 - player.next_fdr)

    score = (
        0.40 * form_score
        + 0.25 * value_score
        + 0.20 * transfer_score
        + 0.15 * fdr_score
    )

    # Soft-penalize obscure backups (very low ownership + low EP) that game
    # value metrics early in the season.
    if player.selected_by_percent < 1.0 and player.ep_next < 3.0 and using_projection:
        score *= 0.35

    return score


def recommend_transfers(
    elements: list[dict[str, Any]],
    teams: dict[int, dict[str, Any]],
    fdr_by_team: dict[int, tuple[float, str]],
    limit: int = 5,
) -> list[PlayerSnapshot]:
    """Rank available outfield + GKP players for the upcoming GW."""
    candidates: list[PlayerSnapshot] = []

    for el in elements:
        status = el.get("status", "a")
        if status in {"u"}:  # unavailable / not in squad lists
            continue
        # Prefer available / doubtful over injured/suspended for recommendations
        if status in {"i", "s"}:
            continue
        form = float(el.get("form") or 0)
        ep_next = float(el.get("ep_next") or 0)
        # Require some signal: live form, or projected EP (covers pre-season)
        if form <= 0 and ep_next <= 0:
            continue
        # Skip ultra-low EP projections unless they already have form
        if form <= 0 and ep_next < 2.0:
            continue

        team_id = el["team"]
        next_fdr, next_fix = fdr_by_team.get(team_id, (None, None))
        player = _build_player(
            el, teams, next_fdr=next_fdr, next_fixture=next_fix
        )
        candidates.append(player)

    candidates.sort(key=score_transfer_target, reverse=True)

    # Diversify a bit by position: take top N overall after soft diversify
    selected: list[PlayerSnapshot] = []
    pos_counts: dict[str, int] = {}
    for player in candidates:
        if len(selected) >= limit:
            break
        # Avoid flooding with one position (max 3 of same)
        if pos_counts.get(player.position, 0) >= 3:
            continue
        selected.append(player)
        pos_counts[player.position] = pos_counts.get(player.position, 0) + 1

    # Fill remaining if diversification blocked us
    if len(selected) < limit:
        chosen_ids = {p.id for p in selected}
        for player in candidates:
            if player.id in chosen_ids:
                continue
            selected.append(player)
            if len(selected) >= limit:
                break

    return selected


def build_weekly_summary(
    bootstrap: dict[str, Any],
    live: dict[str, Any] | None,
    fixtures: list[dict[str, Any]],
    transfer_limit: int = 5,
) -> WeeklySummary:
    from .chips import recommend_chips

    events = bootstrap.get("events") or []
    elements = bootstrap.get("elements") or []
    teams = _team_lookup(bootstrap.get("teams") or [])
    context = resolve_gameweek_context(events)

    gw_points = extract_gw_points(live) if live else {}
    top_scorer, top_by_pos, dream = top_performers(elements, teams, gw_points)

    fdr = build_upcoming_fdr(fixtures, context.upcoming_event_id, teams)
    transfers = recommend_transfers(elements, teams, fdr, limit=transfer_limit)
    chips = recommend_chips(
        context,
        events,
        fixtures,
        transfers,
        elements,
        teams,
        fdr,
    )

    return WeeklySummary(
        context=context,
        top_scorer=top_scorer,
        top_by_position=top_by_pos,
        dream_team=dream,
        transfer_targets=transfers,
        chip_advice=chips,
    )
