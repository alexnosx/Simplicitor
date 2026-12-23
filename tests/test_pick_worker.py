"""Reading and saving off the GUI thread: one end signal, and nothing private in the log."""
import logging

import pytest
from docx import Document
from PySide6.QtCore import QThread

from app.workers import pick_worker
from app.workers.pick_worker import PickSetup, PickWorker
from picking.session import Cell, Column, Row, Sheet, Source
from picking.values import read_value


def _word(path, text="Salariat: Exemplu Secret"):
    document = Document()
    document.add_paragraph(text)
    document.save(path)
    return path


def _sheet():
    return Sheet("S", "facts", [Column("Nume", 0)], [Row(0, [Cell("Ana", read_value("Ana", (".", ",")), Source(0, 0))])])


def _run(action, setup, cancel=False):
    worker, log = PickWorker(action, setup), []
    for name in ("progress", "documents_ready", "saved", "failed", "cancelled", "finished"):
        getattr(worker, name).connect(lambda *a, n=name: log.append((n, *a)))
    if cancel:
        worker.cancel()
    worker.run()
    return log


def test_reading_reports_progress_documents_and_problems(qapp, tmp_path):
    log = _run("read", PickSetup(paths=(_word(tmp_path / "a.docx"), tmp_path / "none.docx")))
    assert [entry[0] for entry in log] == ["progress", "progress", "documents_ready", "finished"]
    assert log[0][1:] == (0, 2) and log[2][1][0].name == "a.docx" and log[2][2][0].startswith("none.docx: ")


def test_cancelling_reading(qapp, tmp_path):
    log = _run("read", PickSetup(paths=(_word(tmp_path / "a.docx"),)), cancel=True)
    assert [entry[0] for entry in log if entry[0] != "progress"] == ["cancelled", "finished"]


def test_an_accepted_save_is_not_cancelled(qapp, tmp_path):
    path = tmp_path / "x.xlsx"
    assert _run("save", PickSetup(sheets=(_sheet(),), destination=path), cancel=True) == [("saved", str(path)), ("finished",)]
    assert path.exists()


def test_failures_have_a_plain_message(qapp, tmp_path, monkeypatch):
    log = _run("save", PickSetup(sheets=(_sheet(),), destination=tmp_path / "x.docx"))
    assert log == [("failed", "Save the table as an Excel file (.xlsx)."), ("finished",)]

    def broken(*_):
        raise RuntimeError("Exemplu Secret in C:/private")
    monkeypatch.setattr(pick_worker, "write_workbook", broken)
    monkeypatch.setattr(pick_worker, "read_documents", broken)
    assert _run("save", PickSetup())[0] == ("failed", pick_worker.SAVE_FAILED)
    assert _run("read", PickSetup())[0] == ("failed", pick_worker.READ_FAILED)
    assert _run("other", PickSetup())[0][0] == "failed"


def test_nothing_private_is_logged(qapp, tmp_path, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    bad = tmp_path / "Dosar Secret.docx"
    bad.write_bytes(b"broken")
    _run("read", PickSetup(paths=(_word(tmp_path / "Contract Secret.docx"), bad)))
    _run("save", PickSetup(sheets=(_sheet(),), destination=tmp_path / "missing" / "Secret.xlsx"))
    assert "Secret" not in caplog.text and str(tmp_path) not in caplog.text


@pytest.mark.parametrize("action", ["read", "save"])
def test_the_worker_returns_to_the_gui_thread(qtbot, tmp_path, action):
    setup = PickSetup(paths=(_word(tmp_path / "a.docx"),), sheets=(_sheet(),), destination=tmp_path / "x.xlsx")
    worker, thread = PickWorker(action, setup), QThread()
    worker.moveToThread(thread)
    thread.started.connect(worker.run)
    with qtbot.waitSignal(worker.finished, timeout=10000):
        thread.start()
    thread.quit()
    assert thread.wait(5000) and worker.thread() is QThread.currentThread()
