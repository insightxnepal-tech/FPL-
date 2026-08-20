"""Configuration loaded from environment variables / .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Load .env from package dir, then repo root, then cwd
_PACKAGE_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _PACKAGE_DIR.parent
for candidate in (_PACKAGE_DIR / ".env", _REPO_ROOT / ".env", Path.cwd() / ".env"):
    if candidate.is_file():
        load_dotenv(candidate, override=False)
        break
else:
    load_dotenv()


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    telegram_chat_id: str
    fpl_user_agent: str
    request_timeout: int
    max_retries: int
    retry_backoff_seconds: float
    hours_before_deadline: int
    top_transfer_count: int
    log_level: str
    dry_run: bool

    @classmethod
    def from_env(cls, *, require_telegram: bool = True) -> "Settings":
        token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()

        if require_telegram:
            missing = [
                name
                for name, value in (
                    ("TELEGRAM_BOT_TOKEN", token),
                    ("TELEGRAM_CHAT_ID", chat_id),
                )
                if not value
            ]
            if missing:
                raise ValueError(
                    f"Missing required environment variable(s): {', '.join(missing)}. "
                    "Copy fpl_telegram/.env.example to .env and fill in your secrets."
                )

        return cls(
            telegram_bot_token=token,
            telegram_chat_id=chat_id,
            fpl_user_agent=os.getenv(
                "FPL_USER_AGENT",
                (
                    "Mozilla/5.0 (compatible; FPLTelegramBot/1.0; "
                    "+https://github.com/local/fpl-telegram)"
                ),
            ),
            request_timeout=int(os.getenv("FPL_REQUEST_TIMEOUT", "20")),
            max_retries=int(os.getenv("FPL_MAX_RETRIES", "3")),
            retry_backoff_seconds=float(os.getenv("FPL_RETRY_BACKOFF", "1.5")),
            hours_before_deadline=int(os.getenv("HOURS_BEFORE_DEADLINE", "36")),
            top_transfer_count=int(os.getenv("TOP_TRANSFER_COUNT", "5")),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            dry_run=os.getenv("DRY_RUN", "").lower() in {"1", "true", "yes"},
        )
