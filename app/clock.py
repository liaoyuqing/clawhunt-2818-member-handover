from __future__ import annotations

from datetime import datetime, timedelta, timezone


class Clock:
    """可控时钟。用例把时间拨到 47h59m / 48h / 72h，避免真实等待 48 小时。"""

    def __init__(self, now: datetime | None = None) -> None:
        self._now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        self._controlled = False

    @property
    def controlled(self) -> bool:
        """是否被用例显式拨动过（真实时钟下为 False）。"""

        return self._controlled

    def now(self) -> datetime:
        return self._now

    def set(self, moment: datetime) -> datetime:
        self._controlled = True
        self._now = self._ensure_utc(moment)
        return self._now

    def advance(self, hours: float = 0, minutes: float = 0) -> datetime:
        self._controlled = True
        self._now = self._now + timedelta(hours=hours, minutes=minutes)
        return self._now

    def reset_to_real(self) -> datetime:
        self._controlled = False
        self._now = datetime.now(timezone.utc)
        return self._now

    @staticmethod
    def _ensure_utc(moment: datetime) -> datetime:
        if moment.tzinfo is None:
            return moment.replace(tzinfo=timezone.utc)
        return moment.astimezone(timezone.utc)
