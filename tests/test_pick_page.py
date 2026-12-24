"""The document view with real mouse events: what is selected is exactly what is picked."""
from pathlib import Path
import time

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from app.config.defaults import PRIMARY_ACCENT_COLOR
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
    assert page.log == [("column", 2, 3), ("cells", 2, 2, 1, 2, 1), ("cells", 2, 1, 1, 3, 2), ("cells", 2, 0, 1, 0, 2)]


TWO_ROWS = TableBlock(
    (("Nume", "Zilele lunii", "", "", "Total"), ("Nume", "1", "2", "3", "Total"),
     ("Exemplu Ana", "8", "CO", "8", "16"), ("Observații", "concediu de odihnă aprobat", "", "", "")),
    heads=2, wide=frozenset({(0, 2), (0, 3), (3, 2), (3, 3), (3, 4)}))


@pytest.fixture
def merged(qtbot):
    view = PickPage()
    view.resize(640, 300)
    qtbot.addWidget(view)
    view.show_document(_document(TWO_ROWS))
    qtbot.waitExposed(view)
    view.log = []
    view.words_picked.connect(lambda s: view.log.append(("words", s)))
    view.cells_picked.connect(lambda *a: view.log.append(("cells", *a)))
    view.column_clicked.connect(lambda *a: view.log.append(("column", *a)))
    return view


def test_titles_over_two_rows_and_over_several_columns(merged):
    port = merged.viewport()
    for row, column in ((0, 0), (1, 0), (1, 2)):
        QTest.mouseClick(port, LEFT, pos=merged.cell_point(0, row, column))
    group = merged.cell_point(0, 1, 3)
    group.setY(merged.cell_point(0, 0, 1).y())  # The far end of "Zilele lunii", above the 3.
    QTest.mouseClick(port, LEFT, pos=group)
    assert merged.log == [("column", 0, 0), ("column", 0, 0), ("column", 0, 2), ("cells", 0, 0, 1, 0, 3)]


def test_a_cell_over_several_columns_is_one_cell(merged):
    port = merged.viewport()
    far = merged.cell_point(0, 2, 4)
    far.setY(merged.cell_point(0, 3, 1).y())  # The far end of the merged cell in the last row.
    QTest.mouseClick(port, LEFT, pos=far)
    drag(merged, merged.cell_point(0, 2, 1), merged.cell_point(0, 3, 1))
    drag(merged, merged.point_of(0, 12, row=3, column=1), merged.point_of(0, 18, row=3, column=1))
    assert merged.log[:2] == [("cells", 0, 3, 1, 3, 1), ("cells", 0, 2, 1, 3, 4)]
    assert picked(merged) == "odihnă" and (merged.log[2][1].row, merged.log[2][1].column) == (3, 1)


def _colours(view, point, right=40):
    """The colours around a point of the view."""
    image = view.viewport().grab().toImage()
    ratio = image.devicePixelRatio()
    return {image.pixelColor(int((point.x() + dx) * ratio), int((point.y() + dy) * ratio)).name()
            for dx in range(right) for dy in range(-10, 7)}


def test_a_picked_cell_over_several_columns_is_tinted_to_its_end(merged):
    session = PickSession()
    session.add_documents([merged.document()])
    session.pick_cells(0, 3, 1, 3, 1)
    merged.set_tints(session.tints(0))
    far = merged.cell_point(0, 2, 4)
    far.setY(merged.cell_point(0, 3, 1).y())
    assert "#d5e4ff" in _colours(merged, merged.cell_point(0, 3, 1)) and "#d5e4ff" in _colours(merged, far, 20)


def test_a_title_over_several_columns_has_its_tick_when_all_are_taken(merged):
    session = PickSession()
    session.add_documents([merged.document()])
    group = merged.cell_point(0, 0, 1)

    def row():
        merged.set_tints(session.tints(0))
        return _colours(merged, group, merged.cell_point(0, 0, 4).x() - group.x() - 6)
    session.pick_cells(0, 0, 1, 0, 2)
    plus = PRIMARY_ACCENT_COLOR.lower()
    assert plus in row()  # Two of the three are taken.
    session.toggle_column(0, 3)
    assert plus not in row()


@pytest.mark.parametrize("below,right", [(6, 0), (30, 0), (200, 0), (0, 400), (30, 400)])
def test_a_drag_that_ends_beside_the_table_takes_the_cells_it_passed(page, below, right):
    end = page.cell_point(2, 3, 2)
    drag(page, page.cell_point(2, 1, 1), QPoint(end.x() + right, end.y() + (14 + below if below else 0)))
    assert page.log == [("cells", 2, 1, 1, 3, 3 if right else 2)]


def test_a_drag_that_ends_above_the_table_reaches_its_first_row(page):
    drag(page, page.cell_point(2, 3, 2), QPoint(page.cell_point(2, 3, 1).x(), 3))
    assert page.log == [("cells", 2, 0, 1, 3, 2)]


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


def test_the_link_stays_in_reach_in_a_narrow_window(merged):
    flips = []
    merged.titles_flipped.connect(flips.append)
    for width in (640, 420, 360):
        merged.resize(width, 300)
        QTest.mouseClick(merged.viewport(), LEFT, pos=merged.link_point(0))
    assert flips == [0, 0, 0]


def test_a_table_without_titles_has_no_title_row(qtbot):
    view = PickPage()
    qtbot.addWidget(view)
    view.resize(500, 300)
    view.show_document(_document(TableBlock((("Nume", "Ana"), ("Funcție", "Operator")), titled=False)))
    log = []
    view.cells_picked.connect(lambda *a: log.append(a))
    QTest.mouseClick(view.viewport(), LEFT, pos=view.cell_point(0, 0, 1))
    assert log == [(0, 0, 1, 0, 1)]


def test_a_table_of_one_row_has_no_titles_link(qtbot):
    page = PickPage()
    page.resize(700, 400)
    qtbot.addWidget(page)
    rows = (("40", "Exemplu Ana", "168"), ("41", "Test Bogdan", "152"))
    page.show_document(PickDocument(Path("Lista.pdf"), (TableBlock(rows[:1], titled=False), TableBlock(rows, titled=False)), (".", ",")))
    page.show()
    flipped = []
    page.titles_flipped.connect(flipped.append)
    for block in (0, 1):
        QTest.mouseClick(page.viewport(), LEFT, pos=page.link_point(block))
    assert flipped == [1]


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
    ("Total 12 345,50 lei", 11, 12, "12 345,50"), ("Total 12\u00a0345 buc", 6, 7, "12\u00a0345"),
    ("de 1 250 000 lei", 6, 7, "1 250 000"), ("tel. 0722 123 456", 11, 12, "123"), ("CNP 190 051 599", 9, 10, "051"),
    ("Rest: -1 250,00 lei", 9, 10, "-1 250,00"), ("Gresie 3\t150,00", 11, 12, "150,00"),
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
