"""The log file holds what the app did, never what stands in a document."""
import logging

import pytest

from app.utils import logging_setup
from app.workers.pick_worker import PickSetup, PickWorker
from tests.picking.pdf_maker import text, write_pdf


@pytest.fixture
def log(tmp_path):
    """The app's own log settings, put back as they were afterwards."""
    loggers = [logging.getLogger(), *map(logging.getLogger, logging_setup._OWN)]
    before = [(logger, logger.level, list(logger.handlers)) for logger in loggers]
    logging_setup.setup_logging(str(tmp_path / "logs"))

    def read():
        return "\n".join(path.read_text(encoding="utf-8") for path in (tmp_path / "logs").iterdir())
    yield read
    for logger, level, handlers in before:
        for handler in set(logger.handlers) - set(handlers):
            logger.removeHandler(handler)
            handler.close()
        logger.setLevel(level)


def test_the_text_of_a_pdf_never_reaches_the_log(qapp, tmp_path, log):
    path = write_pdf(tmp_path / "Dosar.pdf", [text(60, 780, "Salariat Exemplu Secret, salariu 7.850 lei")])
    got = []
    worker = PickWorker("read", PickSetup(paths=(path,)))
    worker.documents_ready.connect(lambda documents, problems: got.extend(documents))
    worker.run()
    assert "Exemplu Secret" in got[0].blocks[0].text
    assert "Secret" not in log() and "7.850" not in log() and "Dosar" not in log()


def test_libraries_only_warn_and_the_app_writes_details(log):
    logging.getLogger("pdfminer.psparser").debug("a word of a document")
    logging.getLogger("some.new.library").info("another word")
    logging.getLogger("some.new.library").warning("a library warns")
    logging.getLogger("app.main_window").debug("the app started")
    assert "word" not in log() and "a library warns" in log() and "the app started" in log()
    assert not logging.getLogger("pdfminer.psparser").isEnabledFor(logging.DEBUG)  # So it costs no time.
