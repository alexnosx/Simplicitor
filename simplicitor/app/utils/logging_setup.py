# simplicitor/app/utils/logging_setup.py
import logging
import logging.handlers
from pathlib import Path
import re

from app.config.defaults import LOG_BACKUP_COUNT, LOG_FILE_NAME

logger = logging.getLogger(__name__)
# Only these write details. A library can put document text into its own: pdfminer logs every
# word of a PDF, which also makes reading ten times slower.
_OWN = ("app", "editing", "extraction", "picking", "templates_engine")
_OLD_LOG = re.compile(r"simplicitor_app\.log(?:\.\d{8})?")  # Its name up to 2.5.1.


def setup_logging(log_dir: str) -> None:
    """Configure application-wide logging with daily file rotation.

    Writes to <log_dir>/simplicitor.log, rotated at midnight,
    keeping LOG_BACKUP_COUNT days of history.

    Privacy rule: file content and user prompts are NEVER logged.
    Only metadata (timestamps, operation type, status, error details) is logged.
    """
    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)

    file_handler = logging.handlers.TimedRotatingFileHandler(
        log_path / LOG_FILE_NAME,
        when="midnight",
        backupCount=LOG_BACKUP_COUNT,
        encoding="utf-8",
    )  # It finds the old files by its own date ending; with another one it keeps them all.

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler.setFormatter(formatter)

    root = logging.getLogger()
    root.setLevel(logging.WARNING)
    root.addHandler(file_handler)
    for name in _OWN:
        logging.getLogger(name).setLevel(logging.DEBUG)

    # Console handler: warnings and above only (keeps dev output clean)
    console = logging.StreamHandler()
    console.setLevel(logging.WARNING)
    console.setFormatter(formatter)
    root.addHandler(console)


def remove_old_logs(*folders: str | Path) -> None:
    """Delete the log files of versions up to 2.5.1: they can hold the text of the user's PDFs.

    Those versions never deleted any. A file that one of them still has open goes at a later start.
    """
    for folder in {Path(folder) for folder in folders}:
        for path in folder.glob("simplicitor_app.log*"):
            if _OLD_LOG.fullmatch(path.name):
                try:
                    path.unlink()
                except OSError as error:
                    logger.warning("An old log file stays for now: %s", type(error).__name__)
