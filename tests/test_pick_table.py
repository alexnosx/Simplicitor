"""The table on the right: reads like a worksheet, and every cross and click reaches the session."""
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit, QPushButton

from app.widgets.pick_table import PickTable
from picking.models import PickDocument, TableBlock, TextBlock
from picking.session import PickSession, Source

LEFT = Qt.MouseButton.LeftButton
ROWS = (("Nr.", "Numele", "Ore"), ("1", "Exemplu Ana-Maria", "168"), ("2", "Test Bogdan", "152"),
        ("3", "Model Cristina", "176"))


@pytest.fixture
def session():
    s = PickSession()
    s.add_documents((PickDocument(Path("Pontaj.docx"), (TableBlock(ROWS),), (".", ",")),
                     PickDocument(Path("Contract.docx"), (TextBlock("Salariat: Exemplu Ana"),
                                                          TextBlock("Salariu: 7.850 lei")), (".", ","))))
    return s


@pytest.fixture
def table(qtbot, session):
    view = PickTable()
    view.resize(560, 420)
    qtbot.addWidget(view)
    view.show_sheet(session)
    return view


def text(view, row, column, role=Qt.ItemDataRole.DisplayRole):
    return view.model().index(row, column).data(role)


def centre(view, row, column):
    return view.visualRect(view.model().index(row, column)).center()


def test_an_empty_sheet_shows_where_the_first_pick_lands(table):
    model = table.model()
    assert model.rowCount() >= 12 and model.columnCount() >= 4
    letters = [model.headerData(c, Qt.Orientation.Horizontal) for c in range(4)]
    assert letters == ["A", "B", "C", "D"] and model.headerData(1, Qt.Orientation.Vertical) == "2"
    assert text(table, 1, 0) == "lands here"
    assert sum(text(table, r, c) == "lands here" for r in range(12) for c in range(4)) == 1


def test_a_taken_table(table, session):
    session.take_table(0)
    table.show_sheet(session)
    assert [e.text() for e in table.findChildren(QLineEdit)] == ["Nr.", "Numele", "Ore"]
    assert text(table, 1, 1) == "Exemplu Ana-Maria" and text(table, 3, 2) == "176"
    assert text(table, 1, 2, Qt.ItemDataRole.TextAlignmentRole) & Qt.AlignmentFlag.AlignRight
    assert not text(table, 1, 1, Qt.ItemDataRole.TextAlignmentRole) & Qt.AlignmentFlag.AlignRight
    assert "lands here" not in [text(table, r, c) for r in range(12) for c in range(4)]
    assert "In the document: Exemplu Ana-Maria" in text(table, 1, 1, Qt.ItemDataRole.ToolTipRole)


def test_the_green_cell_moves_with_the_picks(table, session):
    session.open_document(1)
    session.pick_words(Source(1, 0, 10, 21))
    table.show_sheet(session)
    assert text(table, 1, 0) == "Exemplu Ana" and text(table, 1, 1) == "lands here"
    session.look_at(0, 0)
    table.show_sheet(session)
    assert text(table, 1, 1) == "lands here"


def test_the_document_text_is_in_the_tooltip(table, session):
    session.open_document(1)
    session.pick_words(Source(1, 1, 9, 18))
    table.show_sheet(session)
    assert text(table, 1, 0) == "7850" and "In the document: 7.850 lei" in text(table, 1, 0, Qt.ItemDataRole.ToolTipRole)


def test_html_in_a_document_is_shown_and_never_carried_out(qtbot):
    """Qt loads the picture that such a text names, also from another computer."""
    code = '<img src="file://server/share/x.png">'
    session = PickSession()
    session.add_documents([PickDocument(Path("a.docx"), (TableBlock(((code, "Ore"), (code, "168"))),), (".", ","))])
    session.take_table(0)
    table = PickTable()
    qtbot.addWidget(table)
    table.show_sheet(session)
    tips = [text(table, 1, 0, Qt.ItemDataRole.ToolTipRole), *(e.toolTip() for e in table.findChildren(QLineEdit))]
    assert len(tips) >= 2 and all("<img" not in tip for tip in tips) and all("&lt;img" in tip for tip in tips[:2])


def test_clicks_and_crosses(table, session, qtbot):
    session.take_table(0)
    table.show_sheet(session)
    table.show()
    log = []
    table.cell_clicked.connect(lambda *a: log.append(("cell", *a)))
    table.column_removed.connect(lambda c: log.append(("column", c)))
    table.row_removed.connect(lambda r: log.append(("row", r)))
    QTest.mouseClick(table.viewport(), LEFT, pos=centre(table, 2, 1))
    QTest.mouseClick(table.findChildren(QPushButton)[1], LEFT)
    header = table.verticalHeader()
    port = header.viewport()
    y = header.sectionViewportPosition(2) + header.sectionSize(2) // 2
    QTest.mouseMove(port, QPoint(8, y))
    assert header.hovered() == 2
    QTest.mouseClick(port, LEFT, pos=QPoint(8, y))
    assert log == [("cell", 1, 1), ("column", 1), ("row", 1)]
    # The number of the title row and of empty rows is only a number.
    for section in (0, 6):
        y = header.sectionViewportPosition(section) + 5
        QTest.mouseMove(port, QPoint(8, y))
        QTest.mouseClick(port, LEFT, pos=QPoint(8, y))
    assert len(log) == 3 and header.hovered() == -1


def test_a_title_can_be_typed_over(table, session, qtbot):
    session.take_table(0)
    table.show_sheet(session)
    table.show()
    log = []
    table.column_renamed.connect(lambda *a: log.append(a))
    edit = table.findChildren(QLineEdit)[1]
    edit.selectAll()
    qtbot.keyClicks(edit, "Angajat")
    assert log[-1] == (1, "Angajat")


def test_a_replaced_title_does_nothing_any_more(table, session):
    session.take_table(0)
    table.show_sheet(session)
    old_cross, old_name = table.findChildren(QPushButton)[2], table.findChildren(QLineEdit)[2]
    session.remove_column(0)
    table.show_sheet(session)
    log = []
    table.column_removed.connect(log.append)
    table.column_renamed.connect(lambda *a: log.append(a))
    old_cross.click()
    old_name.textEdited.emit("x")
    assert log == []


def test_an_unnamed_column_asks_for_a_name(table, session):
    session.flip_titles(0)
    session.take_table(0)
    table.show_sheet(session)
    assert {e.placeholderText() for e in table.findChildren(QLineEdit)} == {"Name this column"}


def test_the_green_cell_scrolls_into_view(qtbot):
    s = PickSession()
    words = [TextBlock(f"Câmpul{i}: valoarea {i}") for i in range(12)]
    s.add_documents((PickDocument(Path("a.docx"), tuple(words), (".", ",")),))
    view = PickTable()
    view.resize(420, 300)
    qtbot.addWidget(view)
    view.show()
    for i, block in enumerate(words):
        s.pick_words(Source(0, i, block.text.index(":") + 2, len(block.text)))
        view.show_sheet(s)
    green = view.visualRect(view.model().index(1, 12))
    assert view.viewport().rect().contains(green.center()) and text(view, 1, 12) == "lands here"


def test_what_just_landed_is_shown_for_a_moment(table, session, qtbot):
    session.toggle_column(0, 1)
    table.show_sheet(session)
    role = Qt.ItemDataRole.BackgroundRole
    assert text(table, 1, 0, role) is not None and text(table, 3, 0, role) is not None
    qtbot.waitUntil(lambda: text(table, 1, 0, role) is None, timeout=3000)


def test_a_large_sheet_refreshes_quickly(qtbot):
    import time
    rows = (("Nr.", "Nume", "Ore"), *[(str(i), f"Persoana {i}", "168") for i in range(5000)])
    s = PickSession()
    s.add_documents((PickDocument(Path("a.docx"), (TableBlock(rows),), (".", ",")),))
    view = PickTable()
    qtbot.addWidget(view)
    view.show()
    started = time.perf_counter()
    s.take_table(0)
    view.show_sheet(s)
    view.grab()
    assert time.perf_counter() - started < 2 and view.model().rowCount() == 5001
