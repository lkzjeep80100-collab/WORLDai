from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Iterable

from memory_engine import MemoryRecord


class MemoryStorage(ABC):
    """Persistence contract used by CORE Memory."""

    @abstractmethod
    def save(self, record: MemoryRecord) -> None:
        raise NotImplementedError

    @abstractmethod
    def get(self, record_id: str) -> MemoryRecord | None:
        raise NotImplementedError

    @abstractmethod
    def search(
        self,
        *,
        domain: str | None = None,
        layer: str | None = None,
        status: str | None = "current",
        limit: int = 100,
    ) -> list[MemoryRecord]:
        raise NotImplementedError

    @abstractmethod
    def history(self, record_id: str) -> list[MemoryRecord]:
        raise NotImplementedError

    @abstractmethod
    def count(self) -> int:
        raise NotImplementedError

    @abstractmethod
    def close(self) -> None:
        raise NotImplementedError
