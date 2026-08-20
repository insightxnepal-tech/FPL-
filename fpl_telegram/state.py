"""Persist once-per-gameweek send state so automation does not spam."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_STATE_PATH = Path(
    os.getenv("FPL_STATE_FILE", str(Path(__file__).resolve().parent / ".last_posted.json"))
)


def load_state(path: Path | None = None) -> dict[str, Any]:
    state_path = path or DEFAULT_STATE_PATH
    if not state_path.is_file():
        return {}
    try:
        return json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Could not read state file %s: %s", state_path, exc)
        return {}


def already_posted_for_event(event_id: int | None, path: Path | None = None) -> bool:
    if event_id is None:
        return False
    state = load_state(path)
    return state.get("last_posted_upcoming_event_id") == event_id


def mark_posted(event_id: int | None, path: Path | None = None) -> None:
    if event_id is None:
        return
    state_path = path or DEFAULT_STATE_PATH
    state = load_state(state_path)
    state["last_posted_upcoming_event_id"] = event_id
    try:
        state_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        logger.info("Recorded post for upcoming event_id=%s → %s", event_id, state_path)
    except OSError as exc:
        logger.warning("Could not write state file %s: %s", state_path, exc)
