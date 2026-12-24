"""The pick screen end to end on real files, driven with the mouse, without any AI."""
from datetime import datetime
from pathlib import Path

import pytest
from docx import Document
from openpyxl import load_workbook
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QFileDialog, QLineEdit

from app.config.settings import Settings
from app.widgets.pick_screen import PickScreen
from app.workers.pick_worker import PickWorker
from picking.session import Source
from tests.picking.pdf_maker import table, timesheet, write_pdf

LEFT = Qt.MouseButton.LeftButton


def contract(path, person, job, pay):
    document = Document()
    document.add_heading("Contract de muncă", 1)
    for line in (f"Salariat: {person}, din Ploiești.", f"Funcția: {job}, cod COR 432111.",
                 "Data începerii: 1 martie 2026.", f"Salariul de bază lunar brut: {pay} lei."):
        document.add_paragraph(line)
    document.save(path)
    return path


@pytest.fixture
def screen(qtbot, tmp_path, monkeypatch):
    for name in ("USERPROFILE", "APPDATA", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(tmp_path / "home"))
    widget = PickScreen(Settings(tmp_path / "config"))
    widget.resize(1180, 640)
    qtbot.addWidget(widget)
    widget.show()

    def work(action, setup):
        worker = PickWorker(action, setup)
        worker.progress.connect(widget.show_progress)
        worker.documents_ready.connect(widget.show_documents)
        worker.saved.connect(widget.show_saved)
        worker.failed.connect(widget.show_failure)
        widget.set_busy(True, action)
        worker.run()
        widget.set_busy(False)
    widget.read_requested.connect(lambda setup: work("read", setup))
    widget.save_requested.connect(lambda setup: work("save", setup))
    return widget


def drag(screen, block, words):
    page = screen._page
    text = page.document().blocks[block].text
    start, end = page.point_of(block, text.index(words)), page.point_of(block, text.index(words) + len(words))
    QTest.mousePress(page.viewport(), LEFT, pos=start)
    QTest.mouseMove(page.viewport(), end)
    QTest.mouseRelease(page.viewport(), LEFT, pos=end)


def title(screen, block, column):
    QTest.mouseClick(screen._page.viewport(), LEFT, pos=screen._page.cell_point(block, 0, column))


def click_value(screen, row, column):
    table = screen._table
    QTest.mouseClick(table.viewport(), LEFT, pos=table.visualRect(table.model().index(row + 1, column)).center())


def save_as(monkeypatch, path):
    seen = []

    def answer(_parent, _title, suggested, _filter):
        seen.append(Path(suggested).name)
        return str(path), ""
    monkeypatch.setattr(QFileDialog, "getSaveFileName", answer)
    return seen


def test_a_timesheet_from_pdf_to_excel(screen, tmp_path, monkeypatch):
    screen.add_files((timesheet(tmp_path / "Pontaj.pdf"),))
    assert screen._pages.currentWidget() is screen._work_page and "column titles" in screen._hint.text()
    title(screen, 1, 1)
    title(screen, 1, 2)
    assert screen._hint_btn.text() == "Add their rows too" and "2 more tables" in screen._hint.text()
    screen._hint_btn.click()
    suggested = save_as(monkeypatch, tmp_path / "out.xlsx")
    screen._save_btn.click()
    assert suggested == ["Pontaj.xlsx"] and screen._pages.currentWidget() is screen._saved_page
    assert "Pontaj: 12 rows, 2 columns" in screen._saved_text.text() and not screen.has_work()
    rows = [[c.value for c in row] for row in load_workbook(tmp_path / "out.xlsx")["Pontaj"].iter_rows()]
    assert rows == [["Nume", "Ore lucrate"]] + [[f"Exemplu Persoana{i + 1}", 150 + i] for i in range(12)]


def test_one_click_joins_the_pages_of_a_table_with_titles_only_on_the_first(screen, tmp_path, monkeypatch):
    people = [[str(i), f"Exemplu Ana{i}", str(150 + i)] for i in range(1, 14)]
    pages = [[["Nr.", "Nume", "Ore"], *people[:6]], people[6:12], people[12:]]
    screen.add_files((write_pdf(tmp_path / "Pontaj.pdf", [table(60, 760, [40, 110, 90], rows) for rows in pages]),))
    page = screen._page
    QTest.mouseClick(page.viewport(), LEFT, pos=page.button_point(0))
    assert screen._session.tints(0).whole == {0} and "2 more tables have the same columns" in screen._hint.text()
    QTest.mouseClick(screen._hint_btn, LEFT)
    assert screen._session.tints(0).whole == {0, 2, 4} and screen._hint_btn.isHidden()
    screen._undo_btn.click()
    assert len(screen._session.sheet.rows) == 6
    screen._hint_btn.click()
    save_as(monkeypatch, tmp_path / "out.xlsx")
    screen._save_btn.click()
    rows = [[c.value for c in row] for row in load_workbook(tmp_path / "out.xlsx")["Pontaj"].iter_rows()]
    assert rows == [["Nr.", "Nume", "Ore"]] + [[i, f"Exemplu Ana{i}", 150 + i] for i in range(1, 14)]


def test_facts_from_two_contracts(screen, tmp_path, monkeypatch):
    files = (contract(tmp_path / "Contract Ana.docx", "Exemplu Ana-Maria", "Operator depozit", "7.850"),
             contract(tmp_path / "Contract Bogdan.docx", "Test Bogdan", "Șofer", "9.430"))
    before = [f.read_bytes() for f in files]
    screen.add_files(files)
    assert [screen._files.tabText(i) for i in range(2)] == ["Contract Ana", "Contract Bogdan"]
    for block, words in ((1, "Exemplu Ana-Maria"), (2, "Operator depozit"), (3, "1 martie 2026"), (4, "7.850")):
        drag(screen, block, words)
    assert screen._files.tabText(0) == "Contract Ana  \u2713"
    assert screen._hint_btn.text() == "Next file: Contract Bogdan"
    screen._hint_btn.click()
    assert "Now select <b>Salariat</b> in <b>Contract Bogdan</b>." in screen._hint.text()
    for block, words in ((1, "Test Bogdan"), (2, "Șofer"), (3, "1 martie 2026"), (4, "9.430")):
        drag(screen, block, words)
    assert "This row is complete" in screen._hint.text() and screen._hint_btn.isHidden()
    save_as(monkeypatch, tmp_path / "out.xlsx")
    screen._save_btn.click()
    rows = [[c.value for c in row] for row in load_workbook(tmp_path / "out.xlsx").active.iter_rows()]
    assert rows[0] == ["Salariat", "Funcția", "Data începerii", "Salariul de bază lunar brut"]
    assert [r[0] for r in rows[1:]] == ["Exemplu Ana-Maria", "Test Bogdan"] and [r[3] for r in rows[1:]] == [7850, 9430]
    assert [f.read_bytes() for f in files] == before


def test_the_readme_steps(screen, tmp_path, monkeypatch):
    fixtures = Path(__file__).parent / "extraction" / "fixtures"
    screen.add_files((fixtures / "invoice-01.docx", fixtures / "invoice-03.docx"))
    for number, (day, total) in enumerate((("15 March 2026", "12,500.00"), ("15-Mar-2026", "1,080.50"))):
        QTest.mouseClick(screen._page.viewport(), LEFT, pos=screen._page.cell_point(0, 0, 1))
        for words in (day, total):
            block = next(i for i, b in enumerate(screen._page.document().blocks) if words in getattr(b, "text", ""))
            drag(screen, block, words)
        if not number:
            assert screen._hint_btn.text() == "Next file: invoice-03"
            screen._hint_btn.click()
    save_as(monkeypatch, tmp_path / "out.xlsx")
    screen._save_btn.click()
    rows = [[c.value for c in row] for row in load_workbook(tmp_path / "out.xlsx").active.iter_rows()]
    assert rows == [["Invoice number", "Invoice date", "Final invoice total"],
                    ["00123", datetime(2026, 3, 15), 12500], ["INV-030", datetime(2026, 3, 15), 1080.5]]


def test_checking_a_value_shows_its_file_and_place(screen, tmp_path):
    screen.add_files((contract(tmp_path / "A.docx", "Exemplu Ana", "Operator", "7.850"),
                      contract(tmp_path / "B.docx", "Test Bogdan", "Șofer", "9.430")))
    drag(screen, 1, "Exemplu Ana")
    screen._hint_btn.click()
    assert screen._files.currentIndex() == 1
    click_value(screen, 0, 0)
    assert screen._files.currentIndex() == 0 and "came from the marked place" in screen._hint.text()
    assert screen._page._flash is not None
    screen._hint_btn.click()
    assert screen._session.cell(0, 0) is None and screen._session.target == (0, 0)
    screen._undo_btn.click()
    assert screen._session.cell(0, 0).text == "Exemplu Ana"


def test_clicking_an_empty_cell_moves_the_green_one(screen, tmp_path):
    screen.add_files((contract(tmp_path / "A.docx", "Exemplu Ana", "Operator", "7.850"),))
    drag(screen, 1, "Exemplu Ana")
    drag(screen, 2, "Operator")
    click_value(screen, 1, 0)
    assert screen._session.target == (1, 0)


def test_one_bad_file_is_named_and_the_others_open(screen, tmp_path):
    screen.add_files((write_pdf(tmp_path / "scan.pdf", [b""]), contract(tmp_path / "A.docx", "Ana", "Operator", "1"),
                      tmp_path / "notes.txt"))
    assert screen._files.count() == 1 and screen._pages.currentWidget() is screen._work_page
    assert "scan.pdf: There is no text" in screen._status.text() and "notes.txt: " in screen._status.text()


def test_only_bad_files_stay_on_the_first_page(screen, tmp_path):
    screen.add_files((write_pdf(tmp_path / "scan.pdf", [b""]),))
    assert screen._pages.currentWidget() is screen._start_page and "Scanned PDFs cannot be read" in screen._status.text()


def test_more_files_can_be_added_and_none_twice(screen, tmp_path, monkeypatch):
    first = contract(tmp_path / "A.docx", "Ana", "Operator", "1")
    screen.add_files((first,))
    drag(screen, 1, "Ana")
    second = contract(tmp_path / "B.docx", "Dan", "Operator", "1")
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a: ([str(first), str(second)], ""))
    screen._add_btn.click()
    assert screen._files.count() == 2 and screen._files.currentIndex() == 0 and screen._session.cell(0, 0).text == "Ana"
    screen.add_files((first,))
    assert screen._files.count() == 2 and "already open" in screen._status.text()


def test_files_can_be_dropped(screen, tmp_path):
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(contract(tmp_path / "A.docx", "Ana", "Operator", "1")))])
    enter = QDragEnterEvent(QPoint(9, 9), Qt.DropAction.CopyAction, data, LEFT, Qt.KeyboardModifier.NoModifier)
    screen.dragEnterEvent(enter)
    assert enter.isAccepted()
    screen.dropEvent(QDropEvent(QPointF(9, 9), Qt.DropAction.CopyAction, data, LEFT, Qt.KeyboardModifier.NoModifier))
    assert screen._files.count() == 1


def test_a_failed_save_keeps_the_table(screen, tmp_path, monkeypatch):
    source = contract(tmp_path / "A.docx", "Exemplu Ana", "Operator", "7.850")
    screen.add_files((source,))
    drag(screen, 1, "Exemplu Ana")
    save_as(monkeypatch, tmp_path / "missing" / "x.xlsx")
    screen._save_btn.click()
    assert screen._pages.currentWidget() is screen._work_page and "could not be saved" in screen._status.text()
    assert screen.has_work() and screen._session.cell(0, 0).text == "Exemplu Ana"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: ("", ""))
    screen._save_btn.click()
    assert screen._pages.currentWidget() is screen._work_page


def test_after_saving_the_table_is_still_there(screen, tmp_path, monkeypatch):
    screen.add_files((contract(tmp_path / "A.docx", "Exemplu Ana", "Operator", "7.850"),))
    drag(screen, 1, "Exemplu Ana")
    save_as(monkeypatch, tmp_path / "x.xlsx")
    screen._save_btn.click()
    opened = []
    monkeypatch.setattr("app.widgets.pick_screen.os.startfile", opened.append, raising=False)
    screen._open_btn.click()
    assert opened == [str(tmp_path / "x.xlsx")]
    screen._table_btn.click()
    assert screen._session.cell(0, 0).text == "Exemplu Ana" and not screen.has_work()
    drag(screen, 2, "Operator")
    assert screen.has_work()


def test_leaving_asks_only_when_something_would_be_lost(screen, tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(QDialog, "exec", lambda self: asked.append(self.windowTitle()) or QDialog.DialogCode.Rejected)
    screen.add_files((contract(tmp_path / "A.docx", "Exemplu Ana", "Operator", "7.850"),))
    assert screen.confirm_discard() and asked == []
    drag(screen, 1, "Exemplu Ana")
    assert not screen.confirm_discard() and asked == ["Leave without saving"]
    screen._undo_btn.click()
    assert screen.confirm_discard() and len(asked) == 1


def test_while_busy_nothing_can_be_changed(screen, tmp_path):
    screen.add_files((contract(tmp_path / "A.docx", "Exemplu Ana", "Operator", "7.850"),))
    drag(screen, 1, "Exemplu Ana")
    screen.set_busy(True, "save")
    assert not screen._splitter.isEnabled() and screen._cancel_btn.isHidden()
    screen._change(screen._session.remove_column, 0)
    assert screen._session.has_picks
    screen.set_busy(False)
    assert screen._splitter.isEnabled()
    screen.set_busy(True, "read")
    assert not screen._cancel_btn.isHidden()


def test_a_new_name_can_be_undone_with_the_button(screen, tmp_path, qtbot):
    screen.add_files((contract(tmp_path / "A.docx", "Exemplu Ana", "Operator", "7.850"),))
    drag(screen, 1, "Exemplu Ana")
    edit = screen._table.findChild(QLineEdit)
    edit.setFocus()
    edit.selectAll()
    qtbot.keyClicks(edit, "Angajat")
    screen._undo_btn.click()
    assert screen._table._titles[0].findChild(QLineEdit).text() == "Salariat" and screen._session.has_picks


def test_saving_leaves_no_message_behind(screen, tmp_path, monkeypatch):
    screen.add_files((contract(tmp_path / "A.docx", "Exemplu Ana", "Operator", "7.850"),))
    drag(screen, 1, "Exemplu Ana")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(tmp_path / "out.xlsx"), ""))
    screen._save_btn.click()
    assert screen._pages.currentWidget() is screen._saved_page and screen._status.isHidden()


def test_cancel_answers_at_once_also_beside_open_files(screen, tmp_path):
    screen.add_files((contract(tmp_path / "A.docx", "Exemplu Ana", "Operator", "7.850"),))
    asked = []
    screen.cancel_requested.connect(lambda: asked.append(True))
    screen.set_busy(True, "read")
    assert not screen._cancel_btn.isHidden() and screen._pages.currentWidget() is screen._work_page
    screen._cancel_btn.click()
    assert asked and screen._status.text() == "Cancelling..." and not screen._cancel_btn.isEnabled()
    screen.set_busy(False)
    assert screen._cancel_btn.isHidden() and screen._cancel_btn.isEnabled()


def test_the_names_of_many_files_stay_readable(screen, tmp_path):
    names = [tmp_path / f"Contract munca Exemplu Ana {i}.docx" for i in range(10)]
    screen.add_files(tuple(contract(name, "Exemplu Ana", "Operator", "7.850") for name in names))
    assert min(screen._files.tabRect(i).width() for i in range(10)) >= 110
    screen.add_files((contract(tmp_path / "Exemplu & Fiii.docx", "Test Dan", "Sofer", "7.850"),))
    drag(screen, 1, "Exemplu Ana")
    screen._session.open_document(9)
    screen._session.pick_words(Source(9, 1, 10, 21))
    screen._refresh()
    assert "&" not in screen._hint_btn.text().replace("&&", "")


def test_undo_by_keyboard_leaves_a_name_being_typed_alone(screen, tmp_path, qtbot):
    screen.add_files((contract(tmp_path / "A.docx", "Exemplu Ana", "Operator", "7.850"),))
    drag(screen, 1, "Exemplu Ana")
    edit = screen._table.findChild(QLineEdit)
    edit.setFocus()
    qtbot.keyClicks(edit, "X")
    screen._undo_with_keys()
    assert screen._session.has_picks and edit.text() == "Salariat"
    screen._page.setFocus()
    screen._undo_with_keys()
    assert not screen._session.has_picks


def test_notes_and_hint_are_shown_as_text(screen, tmp_path):
    path = write_pdf(tmp_path / "<b>x.pdf".replace("<", "(").replace(">", ")"), [b"BT /F1 9 Tf 60 780 Td "
                     b"(Enough words on the first page to be read: one two) Tj ET", b""])
    screen.add_files((path,))
    assert screen._note.text() == "Page 2 has no text that can be selected, so it is not shown."
    assert not screen._note.isHidden()


def test_everything_fits_at_the_smallest_window(screen, tmp_path):
    screen.add_files((timesheet(tmp_path / "Pontaj.pdf"),))
    screen.resize(1024, 470)
    assert screen.width() == 1024 and screen._save_btn.isVisible()
    corner = screen._save_btn.mapTo(screen, screen._save_btn.rect().bottomRight())
    assert corner.x() <= screen.width() and corner.y() <= screen.height()
