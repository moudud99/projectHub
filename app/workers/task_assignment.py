import logging
import signal
from threading import Event

from app.core.config import settings
from app.db.session import SessionLocal
from app.services.task_assignment_worker import TaskAssignmentWorker

logger = logging.getLogger("projecthub.assignment_worker")


def main() -> None:
    stopped = Event()

    def stop_worker(_signum: int, _frame: object) -> None:
        stopped.set()

    signal.signal(signal.SIGTERM, stop_worker)
    signal.signal(signal.SIGINT, stop_worker)

    worker = TaskAssignmentWorker(SessionLocal)
    while not stopped.is_set():
        try:
            processed = worker.run_once()
        except Exception:  # pragma: no cover - protects the long-running process
            logger.exception("Task-assignment worker iteration failed")
            processed = False
        if not processed:
            stopped.wait(settings.assignment_worker_poll_seconds)


if __name__ == "__main__":
    main()
