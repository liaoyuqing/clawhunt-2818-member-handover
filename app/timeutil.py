from __future__ import annotations

from datetime import datetime, timezone


def as_utc(value: datetime | None) -> datetime | None:
    """统一成带时区的 UTC 时间；SQLite 会丢时区，读出后按 UTC 补齐。"""

    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def iso(value: datetime | None) -> str | None:
    moment = as_utc(value)
    if moment is None:
        return None
    return moment.isoformat().replace("+00:00", "Z")
