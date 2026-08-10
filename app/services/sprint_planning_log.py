import logging
import tempfile
from pathlib import Path


SPRINT_PLANNING_LOG_PATH = Path(tempfile.gettempdir()) / "projecthub-sprint-planning.log"
_LOGGER_NAME = "projecthub.sprint_planning"


def get_sprint_planning_logger() -> logging.Logger:
    logger = logging.getLogger(_LOGGER_NAME)
    if logger.handlers:
        return logger

    handler = logging.FileHandler(SPRINT_PLANNING_LOG_PATH, encoding="utf-8")
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(message)s", datefmt="%Y-%m-%dT%H:%M:%S")
    )
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger
