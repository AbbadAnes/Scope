from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass
class FrontierItem:
    url: str
    priority: int
    discovered_at: datetime


class Frontier:
    def __init__(self) -> None:
        self._items: list[FrontierItem] = []

    def push(self, item: FrontierItem) -> None:
        self._items.append(item)

    def pop_batch(self, size: int) -> list[FrontierItem]:
        batch = self._items[:size]
        self._items = self._items[size:]
        return batch
