"""The log file holds what the app did, never what stands in a document."""
import logging
import os
import time

import pytest

import main
from app.config.settings import Settings
from app.utils import logging_setup
from app.workers.pick_worker import PickSetup, PickWorker
from tests.picking.pdf_maker import text, write_pdf


@pytest.fixture
def put_back():
    """Undo what the app's log settings change; a test can also do it in between."""
    loggers = [logging.getLogger(), *map(logging.getLogger, logging_setup._OWN)]
    before = [(logger, logger.level, list(logger.handlers)) for logger in loggers]

    def back():
        for logger, level, handlers in before:
            for handler in set(logger.handlers) - set(handlers):
                logger.removeHandler(handler)
                handler.close()
            logger.setLevel(level)
    yield back
    back()


@pytest.fixture
def log(tmp_path, put_back):
    """The app's own log settings, and what they wrote."""
    logging_setup.setup_logging(str(tmp_path / "logs"))
    return lambda: "\n".join(path.read_text(encoding="utf-8") for path in (tmp_path / "logs").iterdir())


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


def test_the_log_keeps_seven_old_days(tmp_path, put_back):
    current = tmp_path / "simplicitor.log"
    for days in range(10, 0, -1):  # The app was last used so many days ago.
        then = time.time() - days * 24 * 3600
        if current.exists():
            os.utime(current, (then, then))
        logging_setup.setup_logging(str(tmp_path))
        logging.getLogger("app").debug("the app started")
        put_back()
    assert len(list(tmp_path.iterdir())) == 1 + 7


OLD = ("simplicitor_app.log", "simplicitor_app.log.20261220")
OTHERS = ("simplicitor.log", "simplicitor.log.20261220", "simplicitor_app.log.zip", "simplicitor_app.log.20261220 - Copy", "x.txt")


def _files(folder, names):
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / name).write_text("nexttoken: (85, b'Salariat Exemplu Secret')", encoding="utf-8")


def _names(folder):
    return sorted(path.name for path in folder.iterdir())


def test_the_logs_of_older_versions_are_deleted_and_nothing_else(tmp_path):
    _files(tmp_path / "Logs", OLD + OTHERS)
    logging_setup.remove_old_logs(tmp_path / "Logs", tmp_path / "missing")
    assert _names(tmp_path / "Logs") == sorted(OTHERS)


def test_an_old_log_in_use_is_deleted_at_the_next_start(tmp_path):
    _files(tmp_path, OLD)
    with (tmp_path / OLD[0]).open("a"):  # An older version is still running.
        logging_setup.remove_old_logs(tmp_path)
        assert _names(tmp_path) == [OLD[0]]
    logging_setup.remove_old_logs(tmp_path)
    assert _names(tmp_path) == []


def test_the_start_of_the_app_deletes_old_logs_also_where_they_were_before(tmp_path, put_back, monkeypatch):
    """The log folder can be changed in the settings. The files written before stay in the usual one."""
    monkeypatch.setattr(main.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(main, "get_app_data_dir", lambda: tmp_path / "config")
    settings = Settings(tmp_path / "config")
    usual, chosen = tmp_path / "Documents" / "Simplicitor" / "Logs", tmp_path / "chosen"
    settings.set("logs_dir", str(chosen))
    settings.save()
    _files(usual, OLD)
    _files(chosen, OLD)
    monkeypatch.setattr(main, "ensure_default_templates", lambda folder: None)

    class Stop(Exception):
        """The start is far enough: everything after this needs a window."""
    def stop(*arguments):
        raise Stop
    monkeypatch.setattr(main, "QApplication", stop)
    with pytest.raises(Stop):
        main.main()
    assert _names(usual) == [] and _names(chosen) == ["simplicitor.log"]
