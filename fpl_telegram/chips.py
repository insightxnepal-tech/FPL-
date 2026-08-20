"""Chip strategy helpers (Wildcard, Free Hit, Bench Boost, Triple Captain)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from .analysis import GameweekContext, PlayerSnapshot


@dataclass
class ChipAdvice:
    chip: str  # WC / FH / BB / TC / HOLD
    verdict: str  # HOLD | CONSIDER | STRONG
    reason: str
    focus: str | None = None  # e.g. recommended TC target


def _fixtures_per_team_for_event(
    fixtures: list[dict[str, Any]], event_id: int
) -> dict[int, int]:
    counts: dict[int, int] = defaultdict(int)
    for fix in fixtures:
        if fix.get("event") != event_id:
            continue
        if fix.get("team_h") is not None:
            counts[int(fix["team_h"])] += 1
        if fix.get("team_a") is not None:
            counts[int(fix["team_a"])] += 1
    return counts


def detect_special_gameweeks(
    fixtures: list[dict[str, Any]],
    events: list[dict[str, Any]],
    from_event_id: int | None,
    look_ahead: int = 4,
) -> dict[str, Any]:
    """
    Detect blank / double gameweeks in the near future from fixture counts.

    A DGW team has 2+ fixtures in one event.
    A BGW signal is when many PL teams have 0 fixtures in an event that exists.
    """
    if from_event_id is None:
        return {"dgw_events": [], "bgw_events": [], "notes": []}

    event_ids = sorted(
        e["id"]
        for e in events
        if e["id"] >= from_event_id and e["id"] < from_event_id + look_ahead
    )
    # Approximate active team universe from fixtures around this window
    all_teams: set[int] = set()
    for fix in fixtures:
        if fix.get("event") in event_ids:
            if fix.get("team_h") is not None:
                all_teams.add(int(fix["team_h"]))
            if fix.get("team_a") is not None:
                all_teams.add(int(fix["team_a"]))

    dgw_events: list[dict[str, Any]] = []
    bgw_events: list[dict[str, Any]] = []

    for eid in event_ids:
        counts = _fixtures_per_team_for_event(fixtures, eid)
        doubles = {tid: n for tid, n in counts.items() if n >= 2}
        if doubles:
            dgw_events.append({"event_id": eid, "teams": doubles})

        if all_teams:
            blank_teams = [tid for tid in all_teams if counts.get(tid, 0) == 0]
            # Flag BGW if a meaningful share of teams blank
            if len(blank_teams) >= max(4, len(all_teams) // 5):
                bgw_events.append(
                    {"event_id": eid, "blank_team_count": len(blank_teams)}
                )

    return {"dgw_events": dgw_events, "bgw_events": bgw_events}


def pick_triple_captain_target(
    transfer_targets: list[PlayerSnapshot],
    elements: list[dict[str, Any]],
    teams: dict[int, dict[str, Any]],
    fdr_by_team: dict[int, tuple[float, str]],
) -> PlayerSnapshot | None:
    """Prefer high projected points, attacking positions, and easier FDR."""
    from .analysis import _build_player

    pool: list[PlayerSnapshot] = list(transfer_targets)
    # Ensure top projected attackers are considered even if not in transfer list
    ranked = sorted(
        elements,
        key=lambda e: float(e.get("ep_next") or e.get("form") or 0),
        reverse=True,
    )
    for el in ranked[:25]:
        if el.get("status") in {"i", "s", "u"}:
            continue
        if el.get("element_type") not in {3, 4}:  # MID/FWD preferred for TC
            continue
        tid = el["team"]
        next_fdr, next_fix = fdr_by_team.get(tid, (None, None))
        pool.append(
            _build_player(el, teams, next_fdr=next_fdr, next_fixture=next_fix)
        )

    if not pool:
        return None

    def tc_key(p: PlayerSnapshot) -> tuple:
        fdr = p.next_fdr if p.next_fdr is not None else 3.0
        signal = p.ep_next if p.ep_next > 0 else p.form
        # Prefer FWD slightly, then MID; lower FDR better
        pos_bonus = 2 if p.position == "FWD" else 1 if p.position == "MID" else 0
        return (signal, pos_bonus, -fdr, p.points_per_game)

    return max(pool, key=tc_key)


def recommend_chips(
    context: GameweekContext,
    events: list[dict[str, Any]],
    fixtures: list[dict[str, Any]],
    transfer_targets: list[PlayerSnapshot],
    elements: list[dict[str, Any]],
    teams: dict[int, dict[str, Any]],
    fdr_by_team: dict[int, tuple[float, str]],
) -> list[ChipAdvice]:
    """
    Produce general chip guidance for the upcoming GW.

    Does not require a personal team ID — advice is strategy-level.
    """
    gw = context.upcoming_event_id or 1
    special = detect_special_gameweeks(fixtures, events, context.upcoming_event_id)
    dgw_ids = {d["event_id"] for d in special["dgw_events"]}
    bgw_ids = {b["event_id"] for b in special["bgw_events"]}

    upcoming_is_dgw = context.upcoming_event_id in dgw_ids
    upcoming_is_bgw = context.upcoming_event_id in bgw_ids
    near_dgw = sorted(e for e in dgw_ids if e != context.upcoming_event_id)[:1]
    near_bgw = sorted(e for e in bgw_ids if e != context.upcoming_event_id)[:1]

    tc_target = pick_triple_captain_target(
        transfer_targets, elements, teams, fdr_by_team
    )
    tc_focus = None
    if tc_target:
        fixture = tc_target.next_fixture or "TBC"
        fdr = f"{tc_target.next_fdr:.0f}" if tc_target.next_fdr is not None else "?"
        signal = (
            f"xPts {tc_target.ep_next:.1f}"
            if tc_target.ep_next > 0
            else f"form {tc_target.form:.1f}"
        )
        tc_focus = (
            f"{tc_target.name} ({tc_target.team_short}) — {fixture}, "
            f"FDR {fdr}, {signal}"
        )

    advice: list[ChipAdvice] = []

    # --- Triple Captain ---
    if upcoming_is_dgw and tc_target:
        advice.append(
            ChipAdvice(
                chip="TC",
                verdict="STRONG",
                reason=(
                    f"Double Gameweek detected for GW{context.upcoming_event_id}. "
                    "Triple Captain a premium with two fixtures."
                ),
                focus=tc_focus,
            )
        )
    elif gw <= 3:
        advice.append(
            ChipAdvice(
                chip="TC",
                verdict="HOLD",
                reason=(
                    "Too early — save Triple Captain for a premium home fixture "
                    "or a Double Gameweek later."
                ),
                focus=f"Watch list: {tc_focus}" if tc_focus else None,
            )
        )
    elif tc_target and (tc_target.next_fdr or 5) <= 2 and (
        tc_target.ep_next >= 6 or tc_target.form >= 7
    ):
        advice.append(
            ChipAdvice(
                chip="TC",
                verdict="CONSIDER",
                reason="Elite projection + easy fixture. Only use if you won't wait for a DGW.",
                focus=tc_focus,
            )
        )
    else:
        advice.append(
            ChipAdvice(
                chip="TC",
                verdict="HOLD",
                reason="No standout Triple Captain spot this week — keep powder dry.",
                focus=f"Best ordinary captain: {tc_focus}" if tc_focus else None,
            )
        )

    # --- Bench Boost ---
    if upcoming_is_dgw:
        advice.append(
            ChipAdvice(
                chip="BB",
                verdict="STRONG",
                reason=(
                    f"GW{context.upcoming_event_id} looks like a Double Gameweek — "
                    "Bench Boost is strongest when most of your XV play twice."
                ),
            )
        )
    elif near_dgw:
        advice.append(
            ChipAdvice(
                chip="BB",
                verdict="HOLD",
                reason=f"Save Bench Boost for the upcoming DGW (GW{near_dgw[0]}).",
            )
        )
    else:
        advice.append(
            ChipAdvice(
                chip="BB",
                verdict="HOLD",
                reason=(
                    "No DGW signal yet. Only Bench Boost a normal GW if all 15 "
                    "have clean starts and easy fixtures."
                ),
            )
        )

    # --- Free Hit ---
    if upcoming_is_bgw:
        advice.append(
            ChipAdvice(
                chip="FH",
                verdict="STRONG",
                reason=(
                    f"Blank Gameweek signal for GW{context.upcoming_event_id} — "
                    "Free Hit to field 11 who actually play."
                ),
            )
        )
    elif near_bgw:
        advice.append(
            ChipAdvice(
                chip="FH",
                verdict="HOLD",
                reason=f"Keep Free Hit for the Blank Gameweek (GW{near_bgw[0]}).",
            )
        )
    else:
        advice.append(
            ChipAdvice(
                chip="FH",
                verdict="HOLD",
                reason="No Blank Gameweek ahead in the near fixture list — save Free Hit.",
            )
        )

    # --- Wildcard ---
    if gw <= 2:
        advice.append(
            ChipAdvice(
                chip="WC",
                verdict="HOLD",
                reason=(
                    "Season just started. Avoid Wildcard unless your squad is broken — "
                    "use free hits/transfers to settle."
                ),
            )
        )
    elif near_bgw or near_dgw:
        target = near_bgw[0] if near_bgw else near_dgw[0]
        kind = "BGW" if near_bgw else "DGW"
        advice.append(
            ChipAdvice(
                chip="WC",
                verdict="CONSIDER",
                reason=(
                    f"Plan Wildcard 1–2 weeks before the {kind} (GW{target}) "
                    "to build the right template."
                ),
            )
        )
    elif gw in {8, 9, 10, 16, 17, 18}:
        advice.append(
            ChipAdvice(
                chip="WC",
                verdict="CONSIDER",
                reason=(
                    "Typical first-Wildcard window. Use if injuries/price rises "
                    "have stranded your squad."
                ),
            )
        )
    else:
        advice.append(
            ChipAdvice(
                chip="WC",
                verdict="HOLD",
                reason="No forced Wildcard this week — prefer 1–2 precision transfers.",
            )
        )

    return advice
