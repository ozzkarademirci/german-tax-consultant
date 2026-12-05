"""Write serialization and the background categorize job (no statement content is kept)."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from taxa.application.dto import CategorizeResult
from taxa.domain.errors import TaxaError

Spawner = Callable[[Callable[[], None]], None]
Progress = Callable[[int, int], None]
log = logging.getLogger(__name__)


def spawn_thread(work: Callable[[], None]) -> None:
    threading.Thread(target=work, name="taxa-job", daemon=True).start()


class WriteGate:
    """One write operation at a time: the JSON repositories do not lock."""

    def __init__(self) -> None:
        self._lock = threading.Lock()

    def try_acquire(self) -> bool:
        return self._lock.acquire(blocking=False)

    def release(self) -> None:
        self._lock.release()


@dataclass(frozen=True, slots=True)
class JobStatus:
    state: Literal["idle", "running", "finished", "failed"] = "idle"
    done: int = 0
    total: int = 0
    categorized: int = 0
    needs_review: int = 0
    skipped: int = 0
    error: str = ""


class CategorizeJob:
    def __init__(self, gate: WriteGate, spawn: Spawner = spawn_thread) -> None:
        self._gate = gate
        self._spawn = spawn
        self._status = JobStatus()

    @property
    def status(self) -> JobStatus:
        return self._status

    def start(self, run: Callable[[Progress], CategorizeResult]) -> bool:
        """Start `run` in the background; False if another write operation is active."""
        if not self._gate.try_acquire():
            return False
        self._status = JobStatus(state="running")
        log.info("categorize job started")

        def progress(done: int, total: int) -> None:
            self._status = JobStatus(state="running", done=done, total=total)

        def work() -> None:
            try:
                result = run(progress)
                self._status = JobStatus(
                    state="finished",
                    done=self._status.done,
                    total=self._status.total,
                    categorized=result.categorized,
                    needs_review=result.needs_review,
                    skipped=result.skipped,
                )
                log.info("categorize job finished")
            except TaxaError as error:
                log.warning("categorize job failed: %s", type(error).__name__)
                self._status = JobStatus(state="failed", error=str(error))
            except Exception as error:
                log.error("categorize failed: %s", type(error).__name__)
                self._status = JobStatus(state="failed", error="Unexpected error.")
            finally:
                self._gate.release()

        try:
            self._spawn(work)
        except BaseException:
            self._gate.release()
            raise
        return True
