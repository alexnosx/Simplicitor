"""The document view with real mouse events: what is selected is exactly what is picked."""
from pathlib import Path
import time

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from app.widgets.pick_page import PickPage, snap
from picking.models import PickDocument, TableBlock, TextBlock
from picking.session import PickSession, Source

LEFT = Qt.MouseButton.LeftButton
ROWS = (("Nr.", "Numele", "Funcția", "Ore"), ("1", "Exemplu Ana-Maria", "Operator", "168"),
        ("2", "Test Bogdan", "Șofer", "152"), ("3", "Model Cristina", "Contabil", "176"))
TEXT = "Salariat: Exemplu Ana-Maria, cu salariul de 7.850 lei pe lună."


def _document(*blocks, name="Contract.docx"):
    return PickDocument(Path(name), blocks, (".", ","))


@pytest.fixture
def page(qtbot):
    view = PickPage()
    view.resize(640, 520)
    qtbot.addWidget(view)
    view.show_document(_document(TextBlock("Contract", 1), TextBlock(TEXT), TableBlock(ROWS),
                                 TextBlock("Rândul de după tabel."), TextBlock("Un punct", bullet=True)))
    qtbot.waitExposed(view)
    view.log = []
    view.words_picked.connect(lambda s: view.log.append(("words", s)))
    view.cells_picked.connect(lambda *a: view.log.append(("cells", *a)))
    view.column_clicked.connect(lambda *a: view.log.append(("column", *a)))
    view.table_requested.connect(lambda b: view.log.append(("table", b)))
    view.titles_flipped.connect(lambda b: view.log.append(("flip", b)))
    return view


def drag(view, start, end):
    port = view.viewport()
    QTest.mousePress(port, LEFT, pos=start)
    QTest.mouseMove(port, QPoint((start.x() + end.x()) // 2, (start.y() + end.y()) // 2))
    QTest.mouseMove(port, end)
    QTest.mouseRelease(port, LEFT, pos=end)


def words(view, block, start, end, last=None):
    """Drag from the middle of one letter to the middle of another."""
    drag(view, view.point_of(block, start), view.point_of(block if last is None else last, end))


def picked(view):
    kind, source = view.log[-1]
    assert kind == "words"
    session = PickSession()
    session.add_documents([view.document()])
    return session.text_of(source)


@pytest.mark.parametrize("part,expected", [
    ("Exemplu Ana-Maria", "Exemplu Ana-Maria"), ("mplu Ana-Ma", "Exemplu Ana-Maria"),
    ("7.850 lei", "7.850 lei"), ("50", "7.850"), ("7.8", "7.850"), ("Ana-Maria, ", "Ana-Maria"),
    (": Exemplu", "Exemplu"), ("lei pe lună.", "lei pe lună"),
])
def test_dragging_takes_whole_words_and_whole_numbers(page, part, expected):
    start = TEXT.index(part)
    words(page, 1, start, start + len(part))
    assert picked(page) == expected and len(page.log) == 1
    words(page, 1, start + len(part), start)  # the same from right to left
    assert picked(page) == expected


def test_dragging_across_paragraphs(page):
    words(page, 0, 0, TEXT.index(","), last=1)
    assert picked(page) == "Contract Salariat: Exemplu Ana-Maria"
    words(page, 3, 0, 8, last=4)
    assert picked(page) == "Rândul de după tabel. Un punct"


def test_a_drag_from_text_into_a_table_stops_at_the_text(page):
    drag(page, page.point_of(1, TEXT.index("pe")), page.cell_point(2, 2, 1))
    assert picked(page) == "pe lună"


def test_a_click_on_text_picks_nothing_and_a_double_click_one_word(page):
    port, point = page.viewport(), page.point_of(1, TEXT.index("850"))
    QTest.mouseClick(port, LEFT, pos=page.point_of(3, 2))
    drag(page, page.point_of(3, 3), page.point_of(3, 3) + QPoint(2, 1))  # a click by an unsteady hand
    assert page.log == []
    QTest.mouseDClick(port, LEFT, pos=point)
    assert picked(page) == "7.850" and len(page.log) == 1
    QTest.mouseClick(port, LEFT, pos=point)  # the third click of a triple click
    assert len(page.log) == 1


def test_titles_cells_and_blocks_of_cells(page):
    port = page.viewport()
    QTest.mouseClick(port, LEFT, pos=page.cell_point(2, 0, 3))
    QTest.mouseClick(port, LEFT, pos=page.cell_point(2, 2, 1))
    drag(page, page.cell_point(2, 3, 2), page.cell_point(2, 1, 1))
    drag(page, page.cell_point(2, 0, 1), page.cell_point(2, 0, 2))
    assert page.log == [("column", 2, 3), ("cells", 2, 2, 1, 2, 1), ("cells", 2, 3, 2, 1, 1), ("cells", 2, 0, 1, 0, 2)]


def test_a_double_click_on_a_cell_takes_it_once(page):
    port, point = page.viewport(), page.cell_point(2, 2, 1)
    QTest.mousePress(port, LEFT, pos=point)
    QTest.mouseRelease(port, LEFT, pos=point)
    QTest.mouseDClick(port, LEFT, pos=point)
    assert page.log == [("cells", 2, 2, 1, 2, 1)]


def test_words_inside_a_cell(page):
    drag(page, page.point_of(2, 0, row=1, column=1), page.point_of(2, 6, row=1, column=1))
    assert picked(page) == "Exemplu"
    assert (page.log[0][1].row, page.log[0][1].column) == (1, 1)


def test_the_button_and_the_link_above_a_table(page):
    port = page.viewport()
    QTest.mouseClick(port, LEFT, pos=page.button_point(2))
    QTest.mouseClick(port, LEFT, pos=page.link_point(2))
    assert page.log == [("table", 2), ("flip", 2)]


def test_a_table_without_titles_has_no_title_row(qtbot):
    view = PickPage()
    qtbot.addWidget(view)
    view.resize(500, 300)
    view.show_document(_document(TableBlock((("Nume", "Ana"), ("Funcție", "Operator")), titled=False)))
    log = []
    view.cells_picked.connect(lambda *a: log.append(a))
    QTest.mouseClick(view.viewport(), LEFT, pos=view.cell_point(0, 0, 1))
    assert log == [(0, 0, 1, 0, 1)]


def test_the_right_button_and_empty_space_do_nothing(page):
    port = page.viewport()
    QTest.mouseClick(port, Qt.MouseButton.RightButton, pos=page.cell_point(2, 1, 1))
    QTest.mouseClick(port, LEFT, pos=QPoint(3, 3))
    assert page.log == []


def test_taken_parts_are_tinted(page):
    session = PickSession()
    session.add_documents([page.document()])
    session.toggle_column(2, 1)
    session.open_document(0)
    session.pick_words(Source(0, 1, 10, 27))
    before = page.grab().toImage()
    page.set_tints(session.tints(0))
    after = page.grab().toImage()
    cell, word = page.cell_point(2, 1, 1), page.point_of(1, 9)

    def colours(image, point):
        ratio = image.devicePixelRatio()
        return {image.pixelColor(int((point.x() + dx) * ratio), int((point.y() + dy) * ratio)).name()
                for dx in range(0, 40, 2) for dy in range(-8, 9, 2)}
    assert "#d5e4ff" in colours(after, cell) and "#d5e4ff" not in colours(before, cell)
    assert "#cfefdd" in colours(after, word) and "#cfefdd" not in colours(before, word)


def test_reveal_scrolls_to_the_source(qtbot):
    view = PickPage()
    view.resize(500, 300)
    qtbot.addWidget(view)
    view.show_document(_document(*[TextBlock(f"Paragraful {i}") for i in range(300)],
                                 TableBlock((ROWS[0], *[ROWS[1]] * 200))))
    assert not view.is_visible(250)
    view.reveal(Source(0, 250, 0, 5))
    assert view.is_visible(250) and not view.is_visible(300, 150)
    view.reveal(Source(0, 300, 0, 1, row=150, column=2))
    assert view.is_visible(300, 150)


def test_a_wide_table_scrolls_sideways(qtbot):
    view = PickPage()
    view.resize(420, 300)
    qtbot.addWidget(view)
    titles = ("Numele", *map(str, range(1, 32)), "Total")
    view.show_document(_document(TableBlock((titles, ("Exemplu Ana", *["8"] * 31, "168")))))
    assert view.horizontalScrollBar().maximum() > 0
    log = []
    view.column_clicked.connect(lambda *a: log.append(a))
    view.reveal(Source(0, 0, 0, 1, row=1, column=32))
    QTest.mouseClick(view.viewport(), LEFT, pos=view.cell_point(0, 0, 32))
    assert log == [(0, 32)]


def test_a_large_table_opens_fast(qtbot):
    view = PickPage()
    view.resize(640, 520)
    qtbot.addWidget(view)
    rows = (("Nr.", "Nume", "Funcție", "Ore", "CO", "CM", "Total"),
            *[(str(i), f"Exemplu Persoana {i}", "Operator depozit", "168", "8", "0", "176") for i in range(2000)])
    started = time.perf_counter()
    view.show_document(_document(TableBlock(rows)))
    view.grab()
    view.verticalScrollBar().setValue(view.verticalScrollBar().maximum())
    view.grab()
    assert time.perf_counter() - started < 2


@pytest.mark.parametrize("text,start,end,expected", [
    ("Rest: -45 lei", 7, 9, "-45"), ("Spor 15% brut", 5, 7, "15%"), ("din 01.03.2026.", 7, 9, "01.03.2026"),
    ("nr. 112/2026 din", 4, 7, "112"), ("10-20 zile", 3, 5, "20"), ("(treizeci) zile", 0, 9, "treizeci"),
    ("30 (treizeci) de", 0, 13, "30 (treizeci)"), ("MODEL S.R.L., CUI", 0, 13, "MODEL S.R.L."),
    ("SC MODEL S.A. și", 3, 13, "MODEL S.A."), ("  Ana  ", 0, 7, "Ana"), ("a, b", 1, 3, ""), ("„Ana”", 0, 5, "Ana"),
    ("RO49AAAA1B31", 4, 6, "RO49AAAA1B31"), ("2026-03-01", 5, 7, "2026-03-01"), ("1,250.00 USD", 3, 5, "1,250.00"),
])
def test_snapping(text, start, end, expected):
    a, z = snap(text, start, end)
    assert text[a:z] == expected


def test_characters_outside_the_basic_plane_do_not_shift_the_pick(qtbot):
    view = PickPage()
    view.resize(500, 300)
    qtbot.addWidget(view)
    text = "😀😀 Salariat: Exemplu Ana"
    view.show_document(_document(TextBlock(text)))
    log = []
    view.words_picked.connect(log.append)
    words(view, 0, text.index("Exemplu"), len(text))
    assert text[log[0].start:log[0].end] == "Exemplu Ana"
