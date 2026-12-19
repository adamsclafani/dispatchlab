"""In-memory background jobs for solves that take longer than a request should."""

import threading
import uuid
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from dispatchlab.api.schemas import JobInfo, JobStatus, SolveResponse


class QueueFullError(RuntimeError):
    """Too many jobs are queued or running."""


class JobStore:
    """Runs jobs on a thread pool and keeps their state in memory.

    At most ``max_active`` jobs may be queued or running; finished jobs are kept until
    ``keep_finished`` newer ones have finished. Nothing survives a restart.
    """

    def __init__(self, workers: int, max_active: int, keep_finished: int) -> None:
        self._pool = ThreadPoolExecutor(workers, thread_name_prefix="job")
        self._max_active = max_active
        self._keep_finished = keep_finished
        self._lock = threading.Lock()
        self._jobs: dict[str, JobInfo] = {}
        self._finished: OrderedDict[str, None] = OrderedDict()

    def submit(self, work: Callable[[], SolveResponse]) -> JobInfo:
        with self._lock:
            if len(self._jobs) - len(self._finished) >= self._max_active:
                raise QueueFullError(
                    f"{self._max_active} jobs are already queued or running; try again later"
                )
            job = JobInfo(id=uuid.uuid4().hex, status=JobStatus.QUEUED, submitted_at=_now())
            self._jobs[job.id] = job
        self._pool.submit(self._run, job.id, work)
        return job

    def get(self, job_id: str) -> JobInfo | None:
        with self._lock:
            return self._jobs.get(job_id)

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _update(self, job_id: str, **changes: object) -> None:
        with self._lock:
            self._jobs[job_id] = self._jobs[job_id].model_copy(update=changes)

    def _run(self, job_id: str, work: Callable[[], SolveResponse]) -> None:
        self._update(job_id, status=JobStatus.RUNNING, started_at=_now())
        try:
            result = work()
        except Exception as exc:  # reported to the client, who cannot see the logs
            self._finish(job_id, status=JobStatus.FAILED, error=str(exc) or type(exc).__name__)
        else:
            self._finish(job_id, status=JobStatus.DONE, result=result)

    def _finish(self, job_id: str, **changes: object) -> None:
        # One critical section, so a job is never seen as finished but still active.
        with self._lock:
            job = self._jobs[job_id]
            self._jobs[job_id] = job.model_copy(update={"finished_at": _now(), **changes})
            self._finished[job_id] = None
            while len(self._finished) > self._keep_finished:
                old, _ = self._finished.popitem(last=False)
                del self._jobs[old]


def _now() -> datetime:
    return datetime.now(UTC)
