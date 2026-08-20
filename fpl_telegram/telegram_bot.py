"""Telegram Bot API helpers for sending formatted Gameweek summaries."""

from __future__ import annotations

import html
import logging
from datetime import datetime, timezone
from typing import Any

import requests

from .analysis import WeeklySummary
from .chips import ChipAdvice

logger = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org"


class TelegramError(RuntimeError):
    """Raised when Telegram sendMessage fails."""


def _esc(text: str | int | float | None) -> str:
    return html.escape(str(text if text is not None else "—"))


def _format_cost(cost: float) -> str:
    return f"£{cost:.1f}m"


def _format_ownership(pct: float) -> str:
    return f"{pct:.1f}%"


def _deadline_countdown(deadline: datetime | None) -> str:
    if deadline is None:
        return "TBC"
    now = datetime.now(timezone.utc)
    delta = deadline - now
    if delta.total_seconds() <= 0:
        return f"{deadline.strftime('%a %d %b %Y %H:%M')} UTC (passed)"

    days = delta.days
    hours, rem = divmod(delta.seconds, 3600)
    minutes = rem // 60
    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hours or days:
        parts.append(f"{hours}h")
    parts.append(f"{minutes}m")
    human = " ".join(parts)
    return (
        f"{deadline.strftime('%a %d %b %Y · %H:%M')} UTC\n"
        f"   ⏳ Countdown: <b>{_esc(human)}</b>"
    )


def format_summary_html(summary: WeeklySummary) -> str:
    """Build a clean HTML message for Telegram parse_mode=HTML."""
    ctx = summary.context
    lines: list[str] = [
        f"⚽ <b>FPL Weekly Briefing</b> · {_esc(ctx.finished_name)} → {_esc(ctx.upcoming_name)}",
        "",
    ]

    # Top scorer
    if summary.top_scorer:
        p = summary.top_scorer
        lines.append(
            f"🏆 <b>{_esc(ctx.finished_name)} Top Scorer:</b> "
            f"{_esc(p.name)} ({_esc(p.team_short)}, {_esc(p.position)}) — "
            f"<b>{p.gw_points} pts</b>"
        )
    else:
        lines.append(f"🏆 <b>{_esc(ctx.finished_name)} Top Scorer:</b> Data not available yet")

    # Position leaders
    if summary.top_by_position:
        lines.append("")
        lines.append("📋 <b>Position leaders</b>")
        for pos in ("GKP", "DEF", "MID", "FWD"):
            p = summary.top_by_position.get(pos)
            if not p:
                continue
            lines.append(
                f"  · {_esc(pos)}: {_esc(p.name)} ({_esc(p.team_short)}) — {p.gw_points} pts"
            )

    # Dream team snippet (top 5 by points from dream XI)
    if summary.dream_team:
        lines.append("")
        lines.append("✨ <b>Dream Team highlights</b>")
        for p in sorted(summary.dream_team, key=lambda x: x.gw_points, reverse=True)[:5]:
            lines.append(
                f"  · {_esc(p.name)} ({_esc(p.position)}) — {p.gw_points} pts"
            )

    # Transfer recommendations
    lines.append("")
    lines.append("📈 <b>Top Transfer Recommendations</b>")
    if not summary.transfer_targets:
        lines.append("  No strong targets identified right now.")
    else:
        for i, p in enumerate(summary.transfer_targets, start=1):
            fdr = f"{p.next_fdr:.1f}" if p.next_fdr is not None else "—"
            fixture = p.next_fixture or "TBC"
            form_label = (
                f"Form {_esc(f'{p.form:.1f}')}"
                if p.form > 0
                else f"xPts {_esc(f'{p.ep_next:.1f}')}"
            )
            lines.append(
                f"{i}. <b>{_esc(p.name)}</b> ({_esc(p.team_short)}, {_esc(p.position)})\n"
                f"   💰 {_esc(_format_cost(p.now_cost))} · "
                f"{form_label} · "
                f"Own {_esc(_format_ownership(p.selected_by_percent))}\n"
                f"   🎯 Next: {_esc(fixture)} · FDR {_esc(fdr)} · "
                f"In {p.transfers_in_event:,}"
            )

    # Chip suggestions
    lines.append("")
    lines.append("🎰 <b>Chip Suggestions</b>")
    chip_advice = summary.chip_advice or []
    if not chip_advice:
        lines.append("  No chip guidance available.")
    else:
        icons = {"HOLD": "⏸", "CONSIDER": "🤔", "STRONG": "🔥"}
        for advice in chip_advice:
            a: ChipAdvice = advice
            mark = icons.get(a.verdict, "•")
            lines.append(
                f"{mark} <b>{_esc(a.chip)}</b> — <b>{_esc(a.verdict)}</b>: {_esc(a.reason)}"
            )
            if a.focus:
                lines.append(f"   ↳ {_esc(a.focus)}")

    # Deadline
    lines.append("")
    lines.append(f"⏰ <b>Next Gameweek Deadline ({_esc(ctx.upcoming_name)}):</b>")
    lines.append(f"   {_deadline_countdown(ctx.upcoming_deadline)}")
    lines.append("")
    lines.append("<i>Auto-sent each GW · transfers + chips · Not financial advice</i>")

    return "\n".join(lines)


class TelegramNotifier:
    def __init__(self, bot_token: str, chat_id: str, timeout: int = 20) -> None:
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.timeout = timeout
        self.session = requests.Session()

    @property
    def send_url(self) -> str:
        return f"{TELEGRAM_API}/bot{self.bot_token}/sendMessage"

    def send_html(self, text: str, *, disable_preview: bool = True) -> dict[str, Any]:
        # Telegram message limit is 4096 characters
        if len(text) > 4000:
            text = text[:3990] + "\n…"

        payload = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": disable_preview,
        }
        logger.info("Sending Telegram message to chat_id=%s (%s chars)", self.chat_id, len(text))
        try:
            response = self.session.post(self.send_url, json=payload, timeout=self.timeout)
            data = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise TelegramError(f"Telegram request failed: {exc}") from exc

        if not response.ok or not data.get("ok"):
            raise TelegramError(
                f"Telegram API error: status={response.status_code} body={data}"
            )
        return data

    def send_summary(self, summary: WeeklySummary) -> dict[str, Any]:
        return self.send_html(format_summary_html(summary))

    def close(self) -> None:
        self.session.close()
