"""The document on the pick screen: draws text and tables, and turns the mouse into picks.

Only the visible lines are drawn. Qt's own text view needs seconds for a large table.
"""
from bisect import bisect_right
from dataclasses import dataclass
from itertools import accumulate
import re
import time

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QTextCharFormat, QTextLayout, QTextOption
from PySide6.QtWidgets import QAbstractScrollArea, QApplication

from app.config.defaults import (
    APP_FONT_FAMILY, BORDER_COLOR, FONT_SIZE_BODY_PT, HOVER_ACCENT_COLOR, MUTED_TEXT_COLOR, PICK_COLORS,
    PRIMARY_ACCENT_COLOR, SUCCESS_COLOR, WHITE,
)
from picking.models import PickDocument, TableBlock, TextBlock
from picking.session import Source, Tints
from picking.values import MONEY, is_number

TEXT, ABOVE_TABLE = -1, -2  # Line kinds; a line from 0 on is that row of a table.
TAKE_TABLE, TABLE_TAKEN = "Take the whole table", "\u2713  Whole table taken"
MARGIN, PAD, LINE_WIDTH = 28, 6, 1
TITLE_MARK = 10  # Room for the + or the tick in a title.
CLICK_SLACK = 4  # Pixels the hand may move during a click.
_INK, _GRID, _TITLE_BG = "#1B1B1B", "#8D99A8", "#EFF2F6"
_SELECTION, _HOVER = "#A9CBFF", "#DCE8FF"
_NO_TINTS = Tints({}, {}, {}, {})
# A date, a signed number with its percent sign, or a word: never picked by half. A space parts
# thousands when it is a fixed one, or when decimals or a currency follow: 12 345,50, but not 0722 123 456.
_TOKEN = re.compile(
    r"(?<!\d)\d{1,4}([./-])\d{1,2}\1\d{1,4}(?!\d)"
    r"|(?<![\w.,])[-\u2212]?\d{1,3}(?:[\u00a0\u202f]\d{3})+(?:[.,]\d+)?(?!\d)"
    rf"|(?<![\w.,])[-\u2212]?\d{{1,3}}(?: \d{{3}})+(?:[.,]\d+(?!\d)|(?= ?{MONEY}(?!\w)))"
    r"|(?<!\w)[-\u2212]?\d+(?:[.,]\d+)*%?|\w+")
_ABBREVIATION = re.compile(r"(?:\b\w\.){2,}$")
_QUOTES = "\"'\u201c\u201d\u201e\u2018\u2019\u00ab\u00bb"


def flip_text(table: TableBlock) -> str:
    """The link for a table whose titles were guessed wrong."""
    if table.heads == 1:
        return "The first row is data" if table.titled else "The first row holds titles"
    return f"The first {table.heads} rows " + ("are data" if table.titled else "hold titles")


def snap(text: str, start: int, end: int) -> tuple[int, int]:
    """Grow a selection to whole words and numbers, without the punctuation around it."""
    for token in _TOKEN.finditer(text):
        if token.start() < start < token.end():
            start = token.start()
        if token.start() < end < token.end():
            end = token.end()
    while start < end:
        first, last, inside = text[start], text[end - 1], text[start:end]
        if first.isspace() or first in ".,;:" + _QUOTES or first in "([" and ")]"["([".index(first)] not in inside:
            start += 1
        elif last.isspace() or last in ",;:" + _QUOTES or last == "." and not _ABBREVIATION.search(inside) or (
                last in ")]" and "(["[")]".index(last)] not in inside):
            end -= 1
        else:
            break
    return start, end


@dataclass(frozen=True)
class _Hit:
    """What is under the mouse. zone is text, cell, button or link."""
    line: int
    zone: str
    column: int = -1
    offset: int = 0


def _units(text: str, position: int) -> int:
    """A Python index as Qt counts it, where an emoji is two."""
    return position + sum(ord(c) > 0xFFFF for c in text[:position])


def _index(text: str, units: int) -> int:
    if text.isascii() or units <= 0:
        return max(0, min(units, len(text)))
    return len(text.encode("utf-16-le")[:2 * units].decode("utf-16-le", "ignore"))


class PickPage(QAbstractScrollArea):
    """One document. Every signal names blocks of that document."""

    words_picked = Signal(object)  # a Source with document 0
    cells_picked = Signal(int, int, int, int, int)  # block, first cell, last cell
    column_clicked = Signal(int, int)
    table_requested = Signal(int)
    titles_flipped = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._font = QFont("Calibri", FONT_SIZE_BODY_PT)
        self._cell_font = QFont("Calibri", FONT_SIZE_BODY_PT - 1)
        self._title_font = QFont(self._cell_font)
        self._title_font.setBold(True)
        self._small = QFont(APP_FONT_FAMILY, FONT_SIZE_BODY_PT - 1)
        self._strong = QFont(self._small)
        self._strong.setWeight(QFont.Weight.DemiBold)
        self._document: PickDocument | None = None
        self._tints = _NO_TINTS
        self._lines: list[tuple[int, int]] = []
        self._first: dict[int, int] = {}
        self._tops = [0]
        self._columns: dict[int, list[int]] = {}
        self._layouts: dict = {}
        self._press: _Hit | None = None
        self._drag: _Hit | None = None
        self._hover: _Hit | None = None
        self._flash: Source | None = None
        self._mouse = self._pressed_at = QPoint()
        self._double_click = 0.0
        self._flash_timer = QTimer(self, singleShot=True, interval=1400)
        self._flash_timer.timeout.connect(self._end_flash)
        self._scroll_timer = QTimer(self, interval=40)
        self._scroll_timer.timeout.connect(self._scroll_while_dragging)
        self.viewport().setMouseTracking(True)
        self.setAccessibleName("Your document")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setStyleSheet(f"PickPage {{ background: {WHITE}; border: none; border-top: 1px solid {BORDER_COLOR}; }}"
                           f"PickPage:focus {{ border-top: 1px solid {PRIMARY_ACCENT_COLOR}; }}")

    # What is shown

    def document(self) -> PickDocument | None:
        return self._document

    def show_document(self, document: PickDocument, tints: Tints = _NO_TINTS) -> None:
        """Show another file from its top, or the same file again where it is."""
        same = self._document is not None and self._document.path == document.path
        self._document, self._tints = document, tints
        self._lines, self._first = [], {}
        for index, block in enumerate(document.blocks):
            self._first[index] = len(self._lines)
            self._lines += ([(index, ABOVE_TABLE), *((index, row) for row in range(len(block.rows)))]
                            if isinstance(block, TableBlock) else [(index, TEXT)])
        self._press = self._drag = self._hover = self._flash = None
        self._arrange()
        if not same:
            self.verticalScrollBar().setValue(0)
            self.horizontalScrollBar().setValue(0)

    def set_tints(self, tints: Tints) -> None:
        self._tints = tints
        self.viewport().update()

    def reveal(self, source: Source) -> None:
        """Scroll to where a value came from and outline it for a moment."""
        rect = self._rect_of(source)
        port = self.viewport().size()
        self.verticalScrollBar().setValue(rect.center().y() - port.height() // 2)
        if rect.left() < self.horizontalScrollBar().value() or rect.right() > (
                self.horizontalScrollBar().value() + port.width()):
            self.horizontalScrollBar().setValue(rect.center().x() - port.width() // 2)
        self._flash = source
        self._flash_timer.start()
        self.viewport().update()

    def _end_flash(self) -> None:
        self._flash = None
        self.viewport().update()

    # Where things are

    def point_of(self, block: int, offset: int, row: int = -1, column: int = -1) -> QPoint:
        """A point just inside the letter at offset, in viewport coordinates."""
        layout, origin, text = self._line_layout(block, row, column)
        units = _units(text, offset) + self._prefix(block, row)
        line = layout.lineForTextPosition(min(units, len(layout.text()) - 1))
        x = line.cursorToX(units)[0]
        after = line.cursorToX(units + 1)[0] if units < len(layout.text()) else x
        return self._to_port(origin + QPointF(x + (after - x) / 4, line.y() + line.height() / 2))

    def cell_point(self, block: int, row: int, column: int) -> QPoint:
        """A point at the left of a cell, on its first letters."""
        rect = self._cell_rect(block, row, column)
        return self._to_port(QPointF(rect.left() + min(PAD + 4, rect.width() // 2), rect.top() + 12))

    def button_point(self, block: int) -> QPoint:
        return self._to_port(QPointF(self._button_rect(block).center()))

    def link_point(self, block: int) -> QPoint:
        return self._to_port(QPointF(self._link_rect(block).center()))

    def is_visible(self, block: int, row: int = -1) -> bool:
        line = self._line_of(block, row)
        top = self._tops[line] - self.verticalScrollBar().value()
        return top >= 0 and top + self._height(line) <= self.viewport().height()

    def _to_port(self, point: QPointF) -> QPoint:
        return QPoint(round(point.x()) - self.horizontalScrollBar().value(),
                      round(point.y()) - self.verticalScrollBar().value())

    def _block(self, index: int) -> TextBlock | TableBlock:
        return self._document.blocks[index]

    def _line_of(self, block: int, row: int = -1) -> int:
        return self._first[block] + (row + 1 if row >= 0 else 0)

    def _cell_rect(self, block: int, row: int, column: int) -> QRect:
        lefts, line = self._columns[block], self._line_of(block, row)
        first, last = self._block(block).span(row, column)
        return QRect(lefts[first], self._tops[line], lefts[last + 1] - lefts[first], self._height(line))

    def _is_title(self, block: int, row: int) -> bool:
        return row < self._block(block).title_rows

    def _button_rect(self, block: int) -> QRect:
        metrics = QFontMetrics(self._strong)
        width = max(metrics.horizontalAdvance(t) for t in (TAKE_TABLE, TABLE_TAKEN)) + 26
        right = min(self._columns[block][-1], self.horizontalScrollBar().value() + self.viewport().width() - 12)
        top = self._tops[self._first[block]] + 8 + self._gap(block)
        return QRect(right - width, top, width, metrics.height() + 9)

    def _link_rect(self, block: int) -> QRect:
        """The link stands after the help text, or in its place when there is no room for both."""
        table, metrics = self._block(block), QFontMetrics(self._small)
        link = QRect(MARGIN, self._tops[self._first[block]] + 8 + self._gap(block),
                     metrics.horizontalAdvance(flip_text(table)) + 4, metrics.height() + 9)
        after = metrics.horizontalAdvance(self._help(table.titled)) + 12
        if link.right() + after < self._button_rect(block).left() - 6:
            link.translate(after, 0)
        return link

    @staticmethod
    def _help(titled: bool) -> str:
        return "Click a title to take that column." if titled else "Drag over the cells you want."

    def _rect_of(self, source: Source) -> QRect:
        if source.row >= 0:
            return self._cell_rect(source.block, source.row, source.column)
        layout, origin, text = self._line_layout(source.block)
        start = _units(text, source.start) + self._prefix(source.block, -1)
        end = len(layout.text()) if source.last_block > source.block else (
            _units(text, source.end) + self._prefix(source.block, -1))
        first, last = (layout.lineForTextPosition(min(p, len(layout.text()) - 1)) for p in (start, end))
        if first.lineNumber() == last.lineNumber():
            left, right = first.cursorToX(start)[0], last.cursorToX(end)[0]
        else:
            left, right = 0, first.width()
        return QRectF(origin.x() + left - 2, origin.y() + first.y() - 1, right - left + 4,
                      last.y() + last.height() - first.y() + 2).toRect()

    # Sizes

    def _arrange(self) -> None:
        """Work out column widths and line heights for the present width."""
        self._layouts.clear()
        self._columns.clear()
        if self._document is None:
            return
        room = max(240, self.viewport().width() - 2 * MARGIN)
        for index, block in enumerate(self._document.blocks):
            if isinstance(block, TableBlock):
                self._columns[index] = list(accumulate(self._widths(block, room), initial=MARGIN))
        self._tops = [14, *accumulate((self._measure(i, room) for i in range(len(self._lines))), initial=14)][1:]
        port = self.viewport().size()
        width = max((lefts[-1] + MARGIN for lefts in self._columns.values()), default=0)
        for bar, total, seen in ((self.verticalScrollBar(), self._tops[-1] + 24, port.height()),
                                 (self.horizontalScrollBar(), width, port.width())):
            bar.setRange(0, max(0, total - seen))
            bar.setPageStep(seen)
            bar.setSingleStep(24)
        self.viewport().update()

    def _widths(self, table: TableBlock, room: int) -> list[int]:
        """Fill the page like Word does; shrink to the longest words; then scroll sideways."""
        plain, bold = QFontMetrics(self._cell_font), QFontMetrics(self._title_font)
        natural, least = [], []
        for column in range(table.width):
            whole = longest = 0
            for r, row in enumerate(table.rows[:200]):
                if (r, column + 1) in table.wide:
                    continue  # A cell over several columns takes the room they have.
                title = r < table.title_rows
                metrics, text, mark = bold if title else plain, row[column][:200], TITLE_MARK if title else 0
                whole = max(whole, mark + max(metrics.horizontalAdvance(line) for line in text.split("\n")))
                longest = max(longest, mark + max(metrics.horizontalAdvance(word) for word in text.split() or [""]))
            natural.append(max(24, min(whole, 320) + 2 * PAD + 2))
            least.append(max(24, min(longest, 170) + 2 * PAD + 2))
        if sum(natural) <= room:
            spare = room - sum(natural)
            return [n + spare * n // sum(natural) for n in natural]
        if sum(least) >= room:
            return least
        share = (room - sum(least)) / (sum(natural) - sum(least))
        return [int(small + (large - small) * share) for small, large in zip(least, natural)]

    def _height(self, line: int) -> int:
        return self._tops[line + 1] - self._tops[line]

    def _measure(self, line: int, room: int) -> int:
        index, row = self._lines[line]
        block = self._block(index)
        if row == ABOVE_TABLE:
            return 42 + self._gap(index)
        if row == TEXT:
            if not block.text:
                return 34
            return (round(self._layout(index).boundingRect().height()) + 10 + self._lead(index)
                    + (6 if block.heading else 0))
        metrics = QFontMetrics(self._title_font if row < block.title_rows else self._cell_font)
        height = metrics.height()
        for column, text in enumerate(block.rows[row]):
            if self._repeats_below(block, row, column):
                continue
            if "\n" in text or "\t" in text or metrics.horizontalAdvance(text) > self._cell_room(index, row, column):
                height = max(height, round(self._layout(index, row, column).boundingRect().height()))
        return height + 2 * PAD - 2

    def _gap(self, index: int) -> int:
        """Space above a block that follows a table."""
        return 12 if index and isinstance(self._block(index - 1), TableBlock) else 0

    def _lead(self, index: int) -> int:
        """Space above a paragraph's text: after a table, and for a label such as "Header"."""
        return self._gap(index) + (18 if self._block(index).label else 0)

    def _cell_room(self, block: int, row: int, column: int) -> int:
        lefts, (first, last) = self._columns[block], self._block(block).span(row, column)
        mark = TITLE_MARK if self._is_title(block, row) else 0
        return max(12, lefts[last + 1] - lefts[first] - 2 * PAD - mark)

    def _prefix(self, block: int, row: int) -> int:
        return 2 if row < 0 and self._block(block).bullet else 0

    def _layout(self, block: int, row: int = -1, column: int = -1) -> QTextLayout:
        key = block, row, column
        if key not in self._layouts:
            if len(self._layouts) > 4000:
                self._layouts.clear()
            self._layouts[key] = self._make_layout(*key)
        return self._layouts[key]

    def _make_layout(self, index: int, row: int, column: int) -> QTextLayout:
        block, font, formats = self._block(index), QFont(self._font), []
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        option.setTabStopDistance(40)
        if row >= 0:
            text, width = block.rows[row][column], self._cell_room(index, row, column)
            title = self._is_title(index, row)
            font = QFont(self._title_font if title else self._cell_font)
            if is_number(text) and not title:
                option.setAlignment(Qt.AlignmentFlag.AlignRight)
        else:
            text = ("\u2022 " if block.bullet else "") + block.text
            width = max(240, self.viewport().width() - 2 * MARGIN)
            if block.heading:
                font.setPointSize(FONT_SIZE_BODY_PT + max(1, 5 - block.heading))
                font.setBold(True)
            else:
                at = self._prefix(index, row)
                for span in block.spans:
                    size = _units(span.text, len(span.text))
                    if span.bold or span.italic:
                        found = QTextLayout.FormatRange()
                        found.start, found.length = at, size
                        found.format = QTextCharFormat()
                        found.format.setFontWeight(QFont.Weight.Bold if span.bold else QFont.Weight.Normal)
                        found.format.setFontItalic(span.italic)
                        formats.append(found)
                    at += size
        layout = QTextLayout(text.replace("\n", "\u2028"), font)
        layout.setTextOption(option)
        layout.setFormats(formats)
        layout.setCacheEnabled(True)
        layout.beginLayout()
        y = 0.0
        while (line := layout.createLine()).isValid():
            line.setLineWidth(width)
            line.setPosition(QPointF(0, y))
            y += line.height()
        layout.endLayout()
        return layout

    def _line_layout(self, block: int, row: int = -1, column: int = -1) -> tuple[QTextLayout, QPointF, str]:
        """A line's or cell's layout, where it is drawn, and its text."""
        found = self._block(block)
        top = self._tops[self._line_of(block, row)]
        if row >= 0:
            return self._layout(block, row, column), QPointF(
                self._columns[block][column] + PAD, top + PAD - 1), found.rows[row][column]
        return self._layout(block), QPointF(MARGIN, top + self._lead(block)), found.text

    # Drawing

    def paintEvent(self, event) -> None:
        painter = QPainter(self.viewport())
        painter.fillRect(self.viewport().rect(), QColor(WHITE))
        if self._document is None:
            return
        left, top = self.horizontalScrollBar().value(), self.verticalScrollBar().value()
        painter.translate(-left, -top)
        line = max(0, bisect_right(self._tops, top) - 1)
        while line < len(self._lines) and self._tops[line] < top + self.viewport().height():
            block, row = self._lines[line]
            if row == ABOVE_TABLE:
                self._draw_above_table(painter, block)
            elif row == TEXT:
                self._draw_text(painter, block, line)
            else:
                self._draw_row(painter, block, row, line)
            line += 1
        if self._flash is not None:
            painter.setPen(self._pen(SUCCESS_COLOR, 3))
            painter.drawRoundedRect(self._rect_of(self._flash).adjusted(-2, -2, 2, 2), 3, 3)

    @staticmethod
    def _pen(color: str, width: int = LINE_WIDTH) -> QPen:
        return QPen(QColor(color), width)

    def _draw_text(self, painter: QPainter, index: int, line: int) -> None:
        block, top = self._block(index), self._tops[line]
        painter.setFont(self._small)
        painter.setPen(QColor(MUTED_TEXT_COLOR))
        if not block.text:  # "Page 2", between two pages of a PDF
            middle, right = top + 17, MARGIN + max(240, self.viewport().width() - 2 * MARGIN)
            width = QFontMetrics(self._small).horizontalAdvance(block.label)
            painter.drawText(MARGIN, middle + 5, block.label)
            painter.setPen(QColor(BORDER_COLOR))
            painter.drawLine(MARGIN + width + 10, middle, right, middle)
            return
        if block.label:
            painter.drawText(MARGIN, top + self._lead(index) - 4, block.label)
        layout, origin, text = self._line_layout(index)
        self._draw_marks(painter, layout, origin, text, self._tints.words.get(index, ()),
                         self._selected(line), self._prefix(index, -1))
        painter.setPen(QColor(_INK))
        layout.draw(painter, origin)

    @staticmethod
    def _draw_marks(painter: QPainter, layout: QTextLayout, origin: QPointF, text: str, tints, selected,
                    prefix: int = 0) -> None:
        """Paint tints and the selection behind the letters. Qt's own selections clip the letters."""
        ranges = [(a, z, PICK_COLORS[color][0]) for a, z, color in tints]
        if selected:
            ranges.append((*selected, _SELECTION))
        for a, z, color in ranges:
            start, end = _units(text, a) + prefix, _units(text, z) + prefix
            for number in range(layout.lineCount()):
                line = layout.lineAt(number)
                first, last = max(start, line.textStart()), min(end, line.textStart() + line.textLength())
                if first < last:
                    left, right = line.cursorToX(first)[0], line.cursorToX(last)[0]
                    painter.fillRect(QRectF(origin.x() + left - 1, origin.y() + line.y(), right - left + 2,
                                            line.height()), QColor(color))

    def _draw_above_table(self, painter: QPainter, index: int) -> None:
        table = self._block(index)
        button, link = self._button_rect(index), self._link_rect(index)
        taken = index in self._tints.whole
        hovered = self._hover.zone if self._hover and self._lines[self._hover.line] == (index, ABOVE_TABLE) else ""
        painter.setFont(self._small)
        painter.setPen(QColor(MUTED_TEXT_COLOR))
        middle = Qt.AlignmentFlag.AlignVCenter
        if link.left() > MARGIN:
            painter.drawText(QRect(MARGIN, button.top(), 600, button.height()), middle, self._help(table.titled))
        painter.setPen(QColor(PRIMARY_ACCENT_COLOR))
        if hovered == "link":
            font = QFont(self._small)
            font.setUnderline(True)
            painter.setFont(font)
        if table.can_flip:
            painter.drawText(link, middle, flip_text(table))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(self._strong)
        painter.setPen(self._pen(BORDER_COLOR if taken else PRIMARY_ACCENT_COLOR))
        painter.setBrush(QColor(WHITE if taken else HOVER_ACCENT_COLOR if hovered == "button"
                                else PRIMARY_ACCENT_COLOR))
        painter.drawRoundedRect(button, 6, 6)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QColor(SUCCESS_COLOR if taken else WHITE))
        painter.drawText(button, Qt.AlignmentFlag.AlignCenter, TABLE_TAKEN if taken else TAKE_TABLE)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

    def _draw_row(self, painter: QPainter, index: int, row: int, line: int) -> None:
        table, title = self._block(index), self._is_title(index, row)
        shown = self.horizontalScrollBar().value(), self.horizontalScrollBar().value() + self.viewport().width()
        block = self._selected_cells(index)
        for column in range(table.width):
            if (row, column) in table.wide or title and self._repeats_below(table, row, column):
                continue
            rect, last = self._cell_rect(index, row, column), table.span(row, column)[1]
            above = row
            while title and above and self._repeats_below(table, above - 1, column):
                above -= 1  # A title that reaches down is drawn once, over all of its rows.
            rect.setTop(self._cell_rect(index, above, column).top())
            if rect.right() < shown[0] or rect.left() > shown[1]:
                continue
            taken = [self._tints.titles.get((index, c)) for c in range(column, last + 1)] if title else []
            tint = (None if None in taken else taken[0]) if title else self._tints.cells.get((index, row, column))
            chosen = block is not None and block[0] <= row <= block[2] and block[1] <= column <= block[3]
            hovered = title and self._press is None and self._hover is not None and (
                self._hover.column == column and line - row + above <= self._hover.line <= line)
            several = title and last > column  # Its columns have colours of their own.
            color = (_SELECTION if chosen else PICK_COLORS[tint][0] if tint is not None and not several
                     else _HOVER if hovered else _TITLE_BG if title else WHITE)
            painter.fillRect(rect, QColor(color))
            painter.setPen(QColor(_GRID))
            painter.drawRect(rect)
            layout, origin, text = self._line_layout(index, row, column)
            selected = self._selected(line, column) if block is None else None
            self._draw_marks(painter, layout, origin, text,
                             self._tints.cell_words.get((index, row, column), ()), selected)
            painter.setPen(QColor(_INK))
            layout.draw(painter, origin)
            if title:
                painter.setFont(self._strong)
                painter.setPen(QColor(SUCCESS_COLOR if tint is not None else PRIMARY_ACCENT_COLOR))
                rect.setRight((min(rect.right(), shown[1]) if several else rect.right()) - 3)
                painter.drawText(rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop,
                                 "\u2713" if tint is not None else "+")

    @staticmethod
    def _repeats_below(table: TableBlock, row: int, column: int) -> bool:
        """Whether the title row below shows the same title again, because the cell reaches down."""
        return (row + 1 < table.title_rows and bool(table.rows[row][column])
                and table.rows[row][column] == table.rows[row + 1][column]
                and table.span(row, column) == table.span(row + 1, column))

    # The mouse

    def _hit(self, port: QPoint) -> _Hit | None:
        if self._document is None or not self._lines:
            return None
        x, y = port.x() + self.horizontalScrollBar().value(), port.y() + self.verticalScrollBar().value()
        line = min(max(0, bisect_right(self._tops, y) - 1), len(self._lines) - 1)
        block, row = self._lines[line]
        if row == ABOVE_TABLE:
            point = QPoint(x, y)
            zone = ("button" if self._button_rect(block).contains(point) else
                    "link" if self._block(block).can_flip and self._link_rect(block).contains(point) else "")
            return _Hit(line, zone)
        column = -1
        if row >= 0:
            lefts = self._columns[block]
            if not (lefts[0] <= x <= lefts[-1] and y <= self._tops[line + 1]) and self._press is None:
                return _Hit(line, "")
            column = self._block(block).span(row, min(max(0, bisect_right(lefts, x) - 1), len(lefts) - 2))[0]
        layout, origin, text = self._line_layout(block, row, column)
        found = 0
        for i in range(layout.lineCount()):
            at = layout.lineAt(i)
            if i == layout.lineCount() - 1 or y < origin.y() + at.y() + at.height():
                found = at.xToCursor(x - origin.x())
                break
        offset = _index(text, found - self._prefix(block, row))
        return _Hit(line, "cell" if row >= 0 else "text", column, offset)

    def _ends(self) -> tuple[_Hit, _Hit] | None:
        """The drag from its upper to its lower end."""
        if self._press is None or self._drag is None:
            return None
        ends = sorted((self._press, self._drag), key=lambda hit: (hit.line, hit.column, hit.offset))
        return ends[0], ends[1]

    def _selected_cells(self, block: int) -> tuple[int, int, int, int] | None:
        """The dragged cells of a table, once the drag has left its first cell."""
        a, z = self._press, self._drag
        if a is None or z is None or a.zone != "cell" or z.zone != "cell" or self._lines[a.line][0] != block:
            return None
        if (a.line, a.column) == (z.line, z.column) or self._lines[z.line][0] != block:
            return None
        rows = sorted((self._lines[a.line][1], self._lines[z.line][1]))
        spans = [self._block(block).span(self._lines[hit.line][1], hit.column) for hit in (a, z)]
        return rows[0], min(first for first, _ in spans), rows[1], max(last for _, last in spans)

    def _selected(self, line: int, column: int = -1) -> tuple[int, int] | None:
        """The dragged letters of one paragraph or cell."""
        ends = self._ends()
        if ends is None or self._press.zone not in ("text", "cell"):
            return None
        a, z = ends
        if self._press.zone == "cell":
            same = (a.line, a.column) == (z.line, z.column) == (line, column)
            return (a.offset, z.offset) if same else None
        if column >= 0 or not a.line <= line <= z.line or self._lines[line][1] != TEXT:
            return None
        text = self._block(self._lines[line][0]).text
        return (a.offset if line == a.line else 0,
                z.offset if line == z.line and z.zone == "text" else len(text))

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self._mouse = event.position().toPoint()
        if time.monotonic() - self._double_click < QApplication.doubleClickInterval() / 1000:
            return  # The third click of a triple click: the word was already taken.
        self._press = self._drag = None
        hit = self._hit(self._mouse)
        if hit is not None and hit.zone:
            self._press = self._drag = hit
            self._pressed_at = self._mouse
            self.viewport().update()

    def mouseMoveEvent(self, event) -> None:
        self._mouse = event.position().toPoint()
        if self._press is None:
            hit = self._hit(self._mouse)
            if hit != self._hover:
                self._hover = hit
                self._show_cursor(hit)
                self.viewport().update()
            return
        self._extend()
        outside = not 0 <= self._mouse.y() < self.viewport().height()
        if outside and not self._scroll_timer.isActive():
            self._scroll_timer.start()
        elif not outside:
            self._scroll_timer.stop()

    def _nearest_cell(self, port: QPoint) -> QPoint:
        """The point, or the nearest one inside the table where the drag began."""
        block, across, down = self._lines[self._press.line][0], self.horizontalScrollBar(), self.verticalScrollBar()
        lefts, last = self._columns[block], self._line_of(block, len(self._block(block).rows) - 1)
        x = min(max(port.x() + across.value(), lefts[0] + 1), lefts[-1] - 1)
        y = min(max(port.y() + down.value(), self._tops[self._line_of(block, 0)] + 1), self._tops[last + 1] - 2)
        return QPoint(x - across.value(), y - down.value())

    def _extend(self) -> None:
        hit = self._hit(self._nearest_cell(self._mouse) if self._press.zone == "cell" else self._mouse)
        if hit is not None and hit.zone in ("text", "cell") and hit != self._drag:
            self._drag = hit
            self.viewport().update()

    def _scroll_while_dragging(self) -> None:
        height, y = self.viewport().height(), self._mouse.y()
        if self._press is None or 0 <= y < height:
            self._scroll_timer.stop()
            return
        bar = self.verticalScrollBar()
        bar.setValue(bar.value() + max(-60, min(60, y if y < 0 else y - height + 1)))
        self._extend()

    def _show_cursor(self, hit: _Hit | None) -> None:
        shape = Qt.CursorShape.ArrowCursor
        if hit is not None and hit.zone in ("button", "link"):
            shape = Qt.CursorShape.PointingHandCursor
        elif hit is not None and hit.zone == "cell":
            block, row = self._lines[hit.line]
            shape = Qt.CursorShape.PointingHandCursor if self._is_title(block, row) else Qt.CursorShape.CrossCursor
        elif hit is not None and hit.zone == "text":
            shape = Qt.CursorShape.IBeamCursor
        self.viewport().setCursor(shape)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._press is None:
            return
        self._mouse = event.position().toPoint()
        self._scroll_timer.stop()
        self._extend()
        press, ends = self._press, self._ends()
        clicked = (self._mouse - self._pressed_at).manhattanLength() < CLICK_SLACK
        block, row = self._lines[press.line]
        cells = self._selected_cells(block)
        self._press = self._drag = None
        self.viewport().update()
        if press.zone in ("button", "link"):
            if self._hit(self._mouse) == press:
                (self.table_requested if press.zone == "button" else self.titles_flipped).emit(block)
        elif cells is not None:
            self.cells_picked.emit(block, *cells)
        elif press.zone == "cell":
            a, z = ends
            last = self._block(block).span(row, press.column)[1]
            if self._is_title(block, row) and last > press.column:  # A title over several columns takes them all.
                self.cells_picked.emit(block, row, press.column, row, last)
            elif self._is_title(block, row):
                self.column_clicked.emit(block, press.column)
            elif not clicked and (a.line, a.column) == (z.line, z.column) and z.offset > a.offset:
                self._emit_words(block, a.offset, z.offset, block, row, press.column)
            else:
                self.cells_picked.emit(block, row, press.column, row, press.column)
        elif not clicked:
            self._release_text(*ends)

    def _release_text(self, first: _Hit, last: _Hit) -> None:
        """Turn a drag over paragraphs into one source; a table it ran into is left out."""
        lines = [i for i in range(first.line, last.line + 1) if self._lines[i][1] == TEXT
                 and self._block(self._lines[i][0]).text]
        if not lines:
            return
        start = first.offset if first.zone == "text" and lines[0] == first.line else 0
        end_block = self._lines[lines[-1]][0]
        end = last.offset if last.zone == "text" and lines[-1] == last.line else len(self._block(end_block).text)
        self._emit_words(self._lines[lines[0]][0], start, end, end_block)

    def _emit_words(self, block: int, start: int, end: int, last: int, row: int = -1, column: int = -1) -> None:
        def text(index: int) -> str:
            return self._block(index).text if row < 0 else self._block(index).rows[row][column]
        if last == block:
            start, end = snap(text(block), start, end)
            if start >= end:
                return
        else:
            whole = text(block)
            start = snap(whole, start, len(whole))[0]
            end = snap(text(last), 0, end)[1]
        self.words_picked.emit(Source(0, block, start, end, last_block=last if last != block else -1,
                                      row=row, column=column))

    def mouseDoubleClickEvent(self, event) -> None:
        """Take one word. In a table the first click has already taken the cell."""
        self._double_click = time.monotonic()
        self._press = self._drag = None
        hit = self._hit(event.position().toPoint())
        if event.button() != Qt.MouseButton.LeftButton or hit is None or hit.zone != "text":
            return
        block = self._lines[hit.line][0]
        text = self._block(block).text
        for token in _TOKEN.finditer(text):
            if token.start() <= hit.offset <= token.end():
                self._emit_words(block, token.start(), token.end(), block)
                return

    def leaveEvent(self, event) -> None:
        self._hover = None
        self.viewport().update()
        super().leaveEvent(event)

    def resizeEvent(self, event) -> None:
        """Keep the line at the top in place while the width changes."""
        super().resizeEvent(event)
        if self._document is not None:
            line = max(0, bisect_right(self._tops, self.verticalScrollBar().value()) - 1)
            self._arrange()
            self.verticalScrollBar().setValue(self._tops[line] if line else 0)

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        self.viewport().update()

    def sizeHint(self) -> QSize:
        return QSize(560, 480)
