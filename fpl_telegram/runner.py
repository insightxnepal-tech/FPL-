"""Orchestration: fetch FPL data, analyse, and post to Telegram."""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timedelta, timezone

from .analysis import build_weekly_summary
from .config import Settings
from .fpl_client import FPLClient
from .telegram_bot import TelegramNotifier, format_summary_html

logger = logging.getLogger(__name__)


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
        force=True,
    )


def should_post_now(settings: Settings, deadline: datetime | None) -> bool:
    """
    Return True if we are inside the window ~HOURS_BEFORE_DEADLINE before the
    next GW deadline (default 36h, i.e. 24–48h range).

    Window: [deadline - hours_before - 6h, deadline - hours_before + 6h]
    so a daily cron can catch the right day.
    """
    if deadline is None:
        logger.warning("No upcoming deadline; allowing post.")
        return True

    now = datetime.now(timezone.utc)
    center = deadline - timedelta(hours=settings.hours_before_deadline)
    window_start = center - timedelta(hours=6)
    window_end = center + timedelta(hours=6)

    in_window = window_start <= now <= window_end
    logger.info(
        "Deadline=%s | window=%s → %s | now=%s | in_window=%s",
        deadline.isoformat(),
        window_start.isoformat(),
        window_end.isoformat(),
        now.isoformat(),
        in_window,
    )
    return in_window


def run_summary(
    settings: Settings | None = None,
    *,
    force: bool = False,
) -> str:
    """
    Fetch data, build summary, optionally send to Telegram.

    Returns the formatted HTML message (useful for dry-run / CI logs).
    """
    settings = settings or Settings.from_env(require_telegram=not force)

    with FPLClient(
        user_agent=settings.fpl_user_agent,
        timeout=settings.request_timeout,
        max_retries=settings.max_retries,
        backoff_factor=settings.retry_backoff_seconds,
    ) as client:
        logger.info("Fetching bootstrap-static…")
        bootstrap = client.get_bootstrap_static()

        from .analysis import resolve_gameweek_context

        context = resolve_gameweek_context(bootstrap.get("events") or [])
        live = None
        if context.finished_event_id:
            logger.info("Fetching live data for finished %s…", context.finished_name)
            live = client.get_event_live(context.finished_event_id)
        else:
            logger.warning("No finished gameweek found; top scorers may be empty.")

        logger.info("Fetching fixtures…")
        fixtures = client.get_fixtures()

        summary = build_weekly_summary(
            bootstrap,
            live,
            fixtures,
            transfer_limit=settings.top_transfer_count,
        )

    message = format_summary_html(summary)
    logger.info("Summary built for %s → %s", summary.context.finished_name, summary.context.upcoming_name)

    if not force and not should_post_now(settings, summary.context.upcoming_deadline):
        logger.info(
            "Outside the pre-deadline window (%sh ±6h). Skipping Telegram send. "
            "Use --force to override.",
            settings.hours_before_deadline,
        )
        return message

    if settings.dry_run or not settings.telegram_bot_token:
        logger.info("DRY_RUN / no token — message ready (%s chars)", len(message))
        return message

    notifier = TelegramNotifier(settings.telegram_bot_token, settings.telegram_chat_id)
    try:
        notifier.send_summary(summary)
        logger.info("Telegram message sent successfully.")
    finally:
        notifier.close()

    return message


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Fetch FPL data and post a weekly Gameweek summary to Telegram.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Send even if outside the pre-deadline window.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Build and print the message without calling Telegram.",
    )
    parser.add_argument(
        "--schedule",
        action="store_true",
        help="Run the APScheduler long-running process.",
    )
    parser.add_argument(
        "--log-level",
        default=None,
        help="Override LOG_LEVEL (DEBUG, INFO, WARNING, ERROR).",
    )
    return parser


def _with_dry_run(settings: Settings, dry_run: bool) -> Settings:
    if settings.dry_run == dry_run:
        return settings
    return Settings(
        telegram_bot_token=settings.telegram_bot_token,
        telegram_chat_id=settings.telegram_chat_id,
        fpl_user_agent=settings.fpl_user_agent,
        request_timeout=settings.request_timeout,
        max_retries=settings.max_retries,
        retry_backoff_seconds=settings.retry_backoff_seconds,
        hours_before_deadline=settings.hours_before_deadline,
        top_transfer_count=settings.top_transfer_count,
        log_level=settings.log_level,
        dry_run=dry_run,
    )


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)

    # Dry-run does not require Telegram credentials
    require_telegram = not (args.dry_run or False)
    try:
        settings = Settings.from_env(require_telegram=require_telegram)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2

    if args.dry_run:
        settings = _with_dry_run(settings, True)

    configure_logging(args.log_level or settings.log_level)

    if args.schedule:
        from .scheduler import start_scheduler

        start_scheduler(settings)
        return 0

    try:
        message = run_summary(settings, force=args.force)
        if settings.dry_run:
            print(message)
        return 0
    except Exception:
        logger.exception("FPL Telegram summary failed")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
