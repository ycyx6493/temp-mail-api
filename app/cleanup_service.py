from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import logging

from .database import Database

logger = logging.getLogger(__name__)


class CleanupService:
    def __init__(self, db: Database, retention_days: int, interval_seconds: int):
        self._db = db
        self._retention_days = retention_days
        self._interval_seconds = interval_seconds

    def run_once(self) -> dict[str, int]:
        cutoff_iso = _retention_cutoff_iso(self._retention_days)
        result = self._db.cleanup_expired_data(cutoff_iso)
        logger.info(
            "cleanup finished cutoff=%s deleted_mailboxes=%s deleted_messages=%s",
            cutoff_iso,
            result["deleted_mailboxes"],
            result["deleted_messages"],
        )
        return result

    async def run_forever(self, stop_event: asyncio.Event) -> None:
        while not stop_event.is_set():
            self.run_once()
            await _wait_with_stop(stop_event, self._interval_seconds)


async def _wait_with_stop(stop_event: asyncio.Event, interval_seconds: int) -> None:
    try:
        await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
    except TimeoutError:
        return


def _retention_cutoff_iso(retention_days: int) -> str:
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    return cutoff.isoformat()
