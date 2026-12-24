"""The picked table on the right, drawn like a worksheet. It shows the session and changes nothing."""
from html import escape

from openpyxl.utils import get_column_letter
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QHeaderView, QLineEdit, QPushButton, QStyledItemDelegate, QTableView, QWidget,
)

from app.config.defaults import (
    APP_FONT_FAMILY, BODY_TEXT_COLOR, BORDER_COLOR, CHOICE_SELECTED_COLOR, ERROR_BG_COLOR, ERROR_COLOR,
    FONT_SIZE_BODY_PT, MUTED_TEXT_COLOR, PICK_COLORS, PRIMARY_ACCENT_COLOR, SUCCESS_COLOR, WHITE,
)
from picking.session import PickSession

LANDS_HERE = "lands here"
_MIN_ROWS, _MIN_COLUMNS, _ROW, _NARROW, _TITLE_ROOM, _WIDE = 12, 4, 28, 104, 166, 230
_LANDED, _GREEN, _TITLE, _GRID = "#BFE6CF", "#F0FAF4", "#F7FAFD", "#DDE3EA"
_FLASH_MS = 900


def _tip(text: str) -> str:
    """A tooltip with text from a document. Qt would carry out HTML in it, and load the files it names."""
    return f"<qt>{escape(text)}</qt>"


class _SheetModel(QAbstractTableModel):
    """Row 0 holds the titles; sheet row r is model row r + 1."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.session: PickSession | None = None
        self.landed: tuple[int, int, int, int] | None = None

    def show(self, session: PickSession) -> None:
        self.beginResetModel()
        self.session, self.landed = session, session.landed
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:
        if parent.isValid() or self.session is None:
            return 0
        target = self.session.target[0] + 1 if self.session.target else 0
        return max(_MIN_ROWS, len(self.session.sheet.rows) + 1, target + 1)

    def columnCount(self, parent=QModelIndex()) -> int:
        if parent.isValid() or self.session is None:
            return 0
        target = self.session.target[1] if self.session.target else 0
        return max(_MIN_COLUMNS, len(self.session.sheet.columns), target + 1)

    def is_target(self, index) -> bool:
        return self.session.target == (index.row() - 1, index.column()) and self.cell(index) is None

    def is_looked_at(self, index) -> bool:
        return self.session.looked_at == (index.row() - 1, index.column())

    def cell(self, index):
        return self.session.cell(index.row() - 1, index.column()) if index.row() else None

    def _just_landed(self, index) -> bool:
        if self.landed is None:
            return False
        r1, c1, r2, c2 = self.landed
        return r1 <= index.row() - 1 <= r2 and c1 <= index.column() <= c2

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or self.session is None:
            return None
        cell = self.cell(index)
        if role == Qt.ItemDataRole.DisplayRole:
            if cell is not None:
                return cell.value.shown.replace("\n", " ")
            return LANDS_HERE if index.row() and self.is_target(index) else None
        if role == Qt.ItemDataRole.ToolTipRole and cell is not None:
            return _tip(f"In the document: {' '.join(cell.text.split())[:300]}")
        if role == Qt.ItemDataRole.TextAlignmentRole:
            right = cell is not None and cell.value.kind != "text"
            return int(Qt.AlignmentFlag.AlignVCenter
                       | (Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft))
        if role == Qt.ItemDataRole.BackgroundRole:
            if index.row() == 0:
                return QColor(_TITLE)
            if cell is not None and self._just_landed(index):
                return QColor(_LANDED)
            return QColor(_GREEN) if self.is_target(index) else None
        if role == Qt.ItemDataRole.ForegroundRole:
            return QColor(SUCCESS_COLOR if index.row() and self.is_target(index) else BODY_TEXT_COLOR)
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole:
            return get_column_letter(section + 1) if orientation == Qt.Orientation.Horizontal else str(section + 1)
        return None

    def flags(self, index):
        return Qt.ItemFlag.ItemIsEnabled


class _Delegate(QStyledItemDelegate):
    """The green cell where the next pick lands, and the blue one being checked."""

    def paint(self, painter: QPainter, option, index) -> None:
        model, role = index.model(), Qt.ItemDataRole
        background, text = index.data(role.BackgroundRole), index.data(role.DisplayRole)
        if background is not None:
            painter.fillRect(option.rect, background)
        if text:
            room = option.rect.adjusted(8, 0, -8, 0)
            painter.setFont(self.parent().font())
            painter.setPen(index.data(role.ForegroundRole))
            painter.drawText(room, index.data(role.TextAlignmentRole), painter.fontMetrics().elidedText(
                text, Qt.TextElideMode.ElideRight, room.width()))
        color = (PRIMARY_ACCENT_COLOR if index.row() and model.is_looked_at(index)
                 else SUCCESS_COLOR if index.row() and model.is_target(index) else None)
        if color:
            painter.save()
            painter.setPen(QPen(QColor(color), 2))
            painter.drawRect(option.rect.adjusted(1, 1, -2, -2))
            painter.restore()


class _RowNumbers(QHeaderView):
    """Row numbers that turn into a cross under the mouse, for rows that hold something."""

    removed = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(Qt.Orientation.Vertical, parent)
        self._hovered = -1
        self.setSectionsClickable(True)
        self.setHighlightSections(False)
        self.viewport().setMouseTracking(True)
        self.setDefaultSectionSize(_ROW)
        self.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)

    def hovered(self) -> int:
        return self._hovered

    def _removable(self, section: int) -> bool:
        session = self.model().session
        return session is not None and 1 <= section <= len(session.sheet.rows)

    def _hover(self, section: int) -> None:
        section = section if self._removable(section) else -1
        if section != self._hovered:
            self._hovered = section
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if section >= 0 else Qt.CursorShape.ArrowCursor)
            self.viewport().update()

    def mouseMoveEvent(self, event) -> None:
        self._hover(self.logicalIndexAt(event.position().toPoint()))

    def leaveEvent(self, event) -> None:
        self._hover(-1)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        section = self.logicalIndexAt(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and section == self._hovered and self._removable(section):
            self._hovered = -1
            self.removed.emit(section - 1)

    def paintSection(self, painter: QPainter, rect: QRect, section: int) -> None:
        cross = section == self._hovered
        painter.save()
        painter.fillRect(rect, QColor(ERROR_BG_COLOR if cross else "#F3F5F8"))
        painter.setPen(QColor(_GRID))
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())
        painter.drawLine(rect.topRight(), rect.bottomRight())
        painter.setPen(QColor(ERROR_COLOR if cross else MUTED_TEXT_COLOR))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "\u2715" if cross else str(section + 1))
        painter.restore()

    def sizeHint(self) -> QSize:
        return QSize(max(38, QFontMetrics(self.font()).horizontalAdvance(str(self.count())) + 16), 0)


class _Title(QWidget):
    """A column name that can be typed over, its colour, and its cross."""

    renamed = Signal(str)
    removed = Signal()

    def __init__(self, name: str, color: int, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("pickTitle")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(
            f"QWidget#pickTitle {{ background: {_TITLE}; border-top: 3px solid {PICK_COLORS[color][1]}; }}"
            f"QLineEdit {{ background: transparent; border: none; border-radius: 0; padding: 0 0 0 7px; "
            f"font-weight: 600; color: {BODY_TEXT_COLOR}; }}"
            f"QLineEdit:focus {{ background: {WHITE}; border: 1px solid {PRIMARY_ACCENT_COLOR}; }}"
            f"QPushButton {{ background: transparent; border: none; border-radius: 4px; padding: 0; min-height: 0; "
            f"color: {MUTED_TEXT_COLOR}; }}"
            f"QPushButton:hover, QPushButton:focus {{ background: {ERROR_BG_COLOR}; color: {ERROR_COLOR}; }}")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 3, 3, 0)
        layout.setSpacing(0)
        edit = QLineEdit(name)
        edit.setPlaceholderText("Name this column")
        edit.setAccessibleName("Column name")
        edit.setToolTip(_tip(name) if name else "")
        edit.setCursorPosition(0)
        edit.textEdited.connect(self.renamed)
        cross = QPushButton("\u2715")
        cross.setFixedSize(20, 20)
        cross.setToolTip("Remove this column")
        cross.setAccessibleName("Remove this column")
        cross.clicked.connect(self.removed)
        layout.addWidget(edit, 1)
        layout.addWidget(cross)


class PickTable(QTableView):
    """Rows and columns are those of the session's sheet; the title row is not counted."""

    cell_clicked = Signal(int, int)
    column_renamed = Signal(int, str)
    column_removed = Signal(int)
    row_removed = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFont(QFont(APP_FONT_FAMILY, FONT_SIZE_BODY_PT - 1))
        self.setModel(_SheetModel(self))
        self.setItemDelegate(_Delegate(self))
        numbers = _RowNumbers(self)
        self.setVerticalHeader(numbers)
        numbers.removed.connect(self.row_removed)
        letters = self.horizontalHeader()
        letters.setHighlightSections(False)
        letters.setSectionsClickable(False)
        letters.setFixedHeight(22)
        self.setCornerButtonEnabled(False)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setWordWrap(False)
        self.setAccessibleName("Your Excel table")
        self.setStyleSheet(
            f"QTableView {{ background: {WHITE}; border: none; border-top: 1px solid {BORDER_COLOR}; "
            f"gridline-color: {_GRID}; selection-background-color: {CHOICE_SELECTED_COLOR}; }}"
            f"QHeaderView {{ background: #F3F5F8; }}"
            f"QHeaderView::section {{ background: #F3F5F8; color: {MUTED_TEXT_COLOR}; border: none; padding: 0; "
            f"border-right: 1px solid {_GRID}; border-bottom: 1px solid {_GRID}; }}")
        self._titles: list[_Title] = []
        self.clicked.connect(self._clicked)
        self._flash = QTimer(self, singleShot=True, interval=_FLASH_MS)
        self._flash.timeout.connect(self._end_flash)

    def show_sheet(self, session: PickSession) -> None:
        """Draw the session's current sheet and keep the next place in view."""
        across, down = self.horizontalScrollBar().value(), self.verticalScrollBar().value()
        model = self.model()
        model.show(session)
        self._titles = [_Title(found.name, found.color) for found in session.sheet.columns]
        for column, title in enumerate(self._titles):
            title.renamed.connect(lambda name, t=title: self._from_title(t, self.column_renamed, name))
            title.removed.connect(lambda t=title: self._from_title(t, self.column_removed))
            self.setIndexWidget(model.index(0, column), title)
        self._fit_columns()
        self.horizontalScrollBar().setValue(across)
        self.verticalScrollBar().setValue(down)
        landed = session.landed
        if session.target is not None:
            self.scrollTo(model.index(session.target[0] + 1, session.target[1]))
        elif landed is not None:
            self.scrollTo(model.index(landed[0] + 1, landed[3]))
        if landed is not None:
            self._flash.start()

    def _from_title(self, title: _Title, signal, *values) -> None:
        """Pass on what a title does, unless it was replaced and only waits to be deleted."""
        if title in self._titles:
            signal.emit(self._titles.index(title), *values)

    def _end_flash(self) -> None:
        self.model().landed = None
        self.viewport().update()

    def _fit_columns(self) -> None:
        """Wide enough for the first rows, and together at least as wide as the card."""
        model, session = self.model(), self.model().session
        plain = QFontMetrics(self.font())
        bold = QFontMetrics(QFont(APP_FONT_FAMILY, FONT_SIZE_BODY_PT, QFont.Weight.DemiBold))
        widths = []
        for column in range(model.columnCount()):
            width = _NARROW
            if column < len(session.sheet.columns):
                width = max(width, min(_TITLE_ROOM, bold.horizontalAdvance(session.sheet.columns[column].name) + 38))
                for row in range(min(60, len(session.sheet.rows))):
                    cell = session.cell(row, column)
                    if cell is not None:
                        width = max(width, plain.horizontalAdvance(cell.value.shown[:60]) + 24)
            widths.append(min(_WIDE, width))
        spare = self.viewport().width() - sum(widths)
        for column, width in enumerate(widths):
            self.setColumnWidth(column, width + (spare // len(widths) if spare > 0 else 0))

    def _clicked(self, index) -> None:
        if index.row() > 0:
            self.cell_clicked.emit(index.row() - 1, index.column())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.model().session is not None:
            self._fit_columns()
