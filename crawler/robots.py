from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import threading

from robotexclusionrulesparser import RobotExclusionRulesParser


@dataclass
class RobotsEntry:
    fetched_at: datetime
    rules: RobotExclusionRulesParser


class RobotsCache:
    def __init__(self, ttl_hours: int = 24) -> None:
        self.ttl = timedelta(hours=ttl_hours)
        self._cache: dict[str, RobotsEntry] = {}
        self._lock = threading.Lock()

    def get(self, host: str) -> RobotsEntry | None:
        with self._lock:
            entry = self._cache.get(host)
            if entry is None:
                return None
            if datetime.utcnow() - entry.fetched_at > self.ttl:
                self._cache.pop(host, None)
                return None
            return entry

    def set(self, host: str, rules: RobotExclusionRulesParser) -> None:
        with self._lock:
            self._cache[host] = RobotsEntry(fetched_at=datetime.utcnow(), rules=rules)
