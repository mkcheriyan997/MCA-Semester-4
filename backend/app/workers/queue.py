"""Background job interface - SCAFFOLD ONLY (F1).

A persistent, PostgreSQL-backed job queue is a later feature. This module fixes the
interface so engines can be written against it; there is no working implementation.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Job:
    kind: str
    payload: dict[str, Any] = field(default_factory=dict)
    id: str | None = None


class JobQueue(ABC):
    @abstractmethod
    def enqueue(self, job: Job) -> str: ...

    @abstractmethod
    def claim(self, worker_id: str) -> Job | None: ...

    @abstractmethod
    def complete(self, job_id: str, result: dict[str, Any] | None = None) -> None: ...

    @abstractmethod
    def fail(self, job_id: str, error: str) -> None: ...


class NotImplementedQueue(JobQueue):
    def _no(self, *_a, **_k):
        raise NotImplementedError("Persistent job queue is not implemented in F1")

    enqueue = claim = complete = fail = _no  # type: ignore[assignment]
