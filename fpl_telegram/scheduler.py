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
    Check once per day (default 09:00 UTC) whether we are inside the
    pre-deadline window and post if so.

    Also runs an immediate check on startup.
    """
    scheduler = BackgroundScheduler(timezone="UTC")

    def job() -> None:
        logger.info("Scheduled job tick — evaluating whether to post…")
        try:
            run_summary(settings, force=False)
        except Exception:
            logger.exception("Scheduled summary job failed")

    # Daily at 09:00 UTC — catches the ~36h-before-deadline window
    scheduler.add_job(
        job,
        CronTrigger(hour=9, minute=0),
        id="fpl_weekly_summary",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    logger.info(
        "APScheduler started (daily 09:00 UTC, window=%sh before deadline).",
        settings.hours_before_deadline,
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
