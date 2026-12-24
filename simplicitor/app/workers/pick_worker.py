"""Qt signals around reading files and saving the picked table; no widgets, no AI.

Nothing from a document, no file name and no path goes into the log.
"""
from dataclasses import dataclass
import logging
from pathlib import Path
from threading import Event

from PySide6.QtCore import QCoreApplication, QObject, QThread, Signal, Slot

from picking.models import PickError
from picking.reading import read_documents
from picking.session import Sheet
from picking.workbook import write_workbook

logger = logging.getLogger(__name__)
READ_FAILED = "The files could not be read. Try again."
SAVE_FAILED = "The file could not be saved. Try again."


@dataclass(frozen=True)
class PickSetup:
    """Frozen inputs: paths to read, or sheets to save beside the files they came from."""
    paths: tuple[Path, ...] = ()
    sheets: tuple[Sheet, ...] = ()
    destination: Path | None = None


class PickWorker(QObject):
    """Run one read or one save off the GUI thread."""

    progress = Signal(int, int)
    documents_ready = Signal(object, object)
    saved = Signal(str)
    failed = Signal(str)
    cancelled = Signal()
    finished = Signal()

    def __init__(self, action: str, setup: PickSetup) -> None:
        super().__init__()
        self.action, self.setup = action, setup
        self._cancel = Event()

    def cancel(self) -> None:
        """Stop after the file being read; a save that was accepted finishes."""
        if self.action != "save":
            self._cancel.set()

    @Slot()
    def run(self) -> None:
        """Emit one terminal signal, then finished."""
        try:
            if self.action == "read":
                documents, problems = read_documents(self.setup.paths, self._cancel.is_set, self.progress.emit)
                if self._cancel.is_set():
                    self.cancelled.emit()
                else:
                    self.documents_ready.emit(documents, problems)
            elif self.action == "save":
                self.saved.emit(str(write_workbook(self.setup.sheets, self.setup.destination, self.setup.paths)))
            else:
                raise ValueError("Unknown pick action.")
        except PickError as error:
            self.failed.emit(str(error))
        except Exception as error:
            logger.warning("Pick %s failed: %s", self.action, type(error).__name__)
            self.failed.emit(SAVE_FAILED if self.action == "save" else READ_FAILED)
        finally:
            # Avoid concurrent worker destruction and GUI-side Qt/GIL locking.
            current, gui = QThread.currentThread(), QCoreApplication.instance().thread()
            if self.thread() == current and current != gui:
                self.moveToThread(gui)
            self.finished.emit()
