"""Official FPL API client with User-Agent headers and retry logic."""

from __future__ import annotations

import logging
import time
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

BASE_URL = "https://fantasy.premierleague.com/api/"


class FPLAPIError(RuntimeError):
    """Raised when the FPL API cannot be reached after retries."""


class FPLClient:
    """Thin wrapper around Fantasy Premier League public endpoints."""

    def __init__(
        self,
        user_agent: str,
        timeout: int = 20,
        max_retries: int = 3,
        backoff_factor: float = 1.5,
    ) -> None:
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": user_agent,
                "Accept": "application/json",
                "Accept-Language": "en-GB,en;q=0.9",
            }
        )

        retry = Retry(
            total=max_retries,
            connect=max_retries,
            read=max_retries,
            status=max_retries,
            backoff_factor=backoff_factor,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset({"GET"}),
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)
        self._manual_retries = max_retries
        self._backoff = backoff_factor

    def _get(self, path: str, **params: Any) -> Any:
        url = BASE_URL + path.lstrip("/")
        last_error: Exception | None = None

        for attempt in range(1, self._manual_retries + 1):
            try:
                logger.debug("GET %s params=%s (attempt %s)", url, params or None, attempt)
                response = self.session.get(
                    url, params=params or None, timeout=self.timeout
                )
                if response.status_code == 429:
                    wait = self._backoff * attempt
                    logger.warning("Rate limited (429). Sleeping %.1fs…", wait)
                    time.sleep(wait)
                    continue
                response.raise_for_status()
                return response.json()
            except (requests.RequestException, ValueError) as exc:
                last_error = exc
                wait = self._backoff * attempt
                logger.warning(
                    "FPL request failed (%s). Retrying in %.1fs…", exc, wait
                )
                time.sleep(wait)

        raise FPLAPIError(f"Failed to fetch {url}: {last_error}") from last_error

    def get_bootstrap_static(self) -> dict[str, Any]:
        return self._get("bootstrap-static/")

    def get_event_live(self, event_id: int) -> dict[str, Any]:
        return self._get(f"event/{event_id}/live/")

    def get_fixtures(self, event_id: int | None = None) -> list[dict[str, Any]]:
        if event_id is None:
            return self._get("fixtures/")
        return self._get("fixtures/", event=event_id)

    def close(self) -> None:
        self.session.close()

    def __enter__(self) -> "FPLClient":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()
