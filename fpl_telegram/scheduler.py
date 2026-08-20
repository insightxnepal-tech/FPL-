"""APScheduler-based long-running process for weekly FPL summaries."""

from __future__ import annotations

import logging
import signal
import sys
import time

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from .config import Settings
from .runner import run_summary

logger = logging.getLogger(__name__)


def start_scheduler(settings: Settings) -> None:
    """
    Check twice daily (09:00 and 18:00 UTC) whether to auto-post the
    transfers + chips briefing for the upcoming gameweek.

    Posts at most once per upcoming event id (see state.py).
    Also runs an immediate check on startup.
    """
    scheduler = BackgroundScheduler(timezone="UTC")

    def job() -> None:
        logger.info("Scheduled job tick — evaluating whether to post…")
        try:
            run_summary(settings, force=False)
        except Exception:
            logger.exception("Scheduled summary job failed")

    for hour, job_id in ((9, "fpl_weekly_morning"), (18, "fpl_weekly_evening")):
        scheduler.add_job(
            job,
            CronTrigger(hour=hour, minute=0),
            id=job_id,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
    scheduler.start()
    logger.info(
        "APScheduler started (09:00 & 18:00 UTC). Auto-window ≈12–%sh before deadline.",
        settings.hours_before_deadline + 12,
    )

    # Immediate first pass
    job()

    def _shutdown(signum: int, _frame: object) -> None:
        logger.info("Received signal %s — shutting down scheduler.", signum)
        scheduler.shutdown(wait=False)
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    logger.info("Scheduler running. Press Ctrl+C to stop.")
    while True:
        time.sleep(3600)
