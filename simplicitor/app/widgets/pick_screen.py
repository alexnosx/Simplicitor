"""Pull information into Excel: the document on the left, the table on the right, and no AI."""
from dataclasses import replace
import logging
import os
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal, Slot
from PySide6.QtGui import QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSplitter, QStackedWidget, QTabBar,
    QVBoxLayout, QWidget,
)

from app.config.defaults import (
    APP_FONT_FAMILY, BORDER_COLOR, CHOICE_OUTLINE_COLOR, EXTRACTION_SAVE_FILTER, EXTRACTION_SOURCE_FILTER,
    FONT_SIZE_BODY_PT, INFO_BANNER_BG_COLOR, MUTED_TEXT_COLOR, SUCCESS_COLOR, WARNING_BG_COLOR, WARNING_TEXT_COLOR,
    WHITE,
)
from app.config.settings import Settings
from app.config.styles import workspace_styles
from app.widgets.edit_screen import DropArea
from app.widgets.file_type_picker import file_mark
from app.widgets.pick_page import PickPage
from app.widgets.pick_table import PickTable
from app.widgets.status_banner import StatusBanner
from app.widgets.step_indicator import StepIndicator
from app.workers.pick_worker import PickSetup
from picking.guidance import guidance
from picking.session import PickSession, Source

logger = logging.getLogger(__name__)
STEPS = ["Add files", "Select", "Save"]
_TICK = "  \u2713"


def _count(number: int, one: str) -> str:
    return f"{number} {one if number == 1 else one + 's'}"


class PickScreen(QWidget):
    """Own one pick session. Reading and saving are requested; a worker does them."""

    read_requested = Signal(object)  # PickSetup
    save_requested = Signal(object)  # PickSetup
    cancel_requested = Signal()
    back_requested = Signal()
    busy_changed = Signal(bool)

    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._session = PickSession()
        self._folder = ""
        self._saved_path = ""
        self._busy = self._unsaved = False
        self._split = 0.52  # The document's share of the width, until the user moves the divider.
        self.setObjectName("pickWorkspace")
        self.setAcceptDrops(True)
        self.setFont(QFont(APP_FONT_FAMILY, FONT_SIZE_BODY_PT))
        self.setStyleSheet(workspace_styles())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 14, 24, 10)
        layout.setSpacing(10)
        layout.addLayout(self._build_heading())
        self._pages = QStackedWidget()
        self._start_page, self._work_page, self._saved_page = (
            self._build_start(), self._build_work(), self._build_saved())
        for page in (self._start_page, self._work_page, self._saved_page):
            self._pages.addWidget(page)
        layout.addWidget(self._pages, 1)
        self._status = StatusBanner()
        self._cancel_btn = self._button("Cancel", self._cancel)
        self._cancel_btn.hide()
        bottom = QHBoxLayout()
        bottom.addWidget(self._status, 1)
        bottom.addWidget(self._cancel_btn)
        layout.addLayout(bottom)
        self._undo_keys = QShortcut(QKeySequence.StandardKey.Undo, self)
        self._undo_keys.activated.connect(self._undo_with_keys)
        self._show_page(self._start_page)

    # Building

    def _build_heading(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(12)
        self._back_btn = QPushButton("\u2039 Back")
        self._back_btn.setProperty("link", True)
        self._back_btn.clicked.connect(self.back_requested)
        title = QLabel("Pull information into Excel")
        title.setStyleSheet("font-size: 20px; font-weight: 600;")
        caption = QLabel("Select it in your document. It lands in your table.")
        caption.setStyleSheet(f"color: {MUTED_TEXT_COLOR};")
        self._steps = StepIndicator()
        self._steps.set_steps(STEPS)
        row.addWidget(self._back_btn)
        row.addWidget(title)
        row.addWidget(caption)
        row.addStretch()
        row.addWidget(self._steps)
        return row

    def _build_start(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        self._drop = DropArea()
        self._drop.setObjectName("pickDrop")
        self._drop.setStyleSheet(f"QLabel#pickDrop {{ background: {WHITE}; border-radius: 8px; }}")
        self._drop.setFixedSize(620, 230)
        inner = QVBoxLayout(self._drop)
        inner.addStretch()
        title = QLabel("Drop your Word files or PDFs here")
        title.setStyleSheet("font-size: 17px; font-weight: 600;")
        self._start_text = QLabel("One file or many. You will see each one and pick from it.")
        self._start_text.setStyleSheet(f"color: {MUTED_TEXT_COLOR};")
        self._browse_btn = self._button("Browse files", self.browse, "primary")
        for widget in (title, self._start_text, self._browse_btn):
            inner.addWidget(widget, alignment=Qt.AlignmentFlag.AlignHCenter)
            inner.addSpacing(6)
        inner.addStretch()
        outer.addStretch()
        outer.addWidget(self._drop, alignment=Qt.AlignmentFlag.AlignHCenter)
        outer.addStretch()
        return page

    def _build_work(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        hint = QFrame()
        hint.setObjectName("pickHint")
        hint.setStyleSheet(f"QFrame#pickHint {{ background: {INFO_BANNER_BG_COLOR}; border: 1px solid "
                           f"{CHOICE_OUTLINE_COLOR}; border-radius: 8px; }}")
        hint.setMinimumHeight(46)
        row = QHBoxLayout(hint)
        row.setContentsMargins(14, 5, 10, 5)
        self._hint = QLabel()
        self._hint.setTextFormat(Qt.TextFormat.RichText)
        self._hint.setWordWrap(True)
        self._hint_btn = self._button("", self._hint_clicked, "secondary")
        row.addWidget(self._hint, 1)
        row.addWidget(self._hint_btn)
        layout.addWidget(hint)
        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter.setChildrenCollapsible(False)
        self._splitter.setHandleWidth(12)
        self._splitter.addWidget(self._build_document_card())
        self._splitter.addWidget(self._build_table_card())
        self._splitter.splitterMoved.connect(self._keep_split)
        layout.addWidget(self._splitter, 1)
        return page

    def _build_document_card(self) -> QWidget:
        card, layout = self._card()
        row = QHBoxLayout()
        row.setContentsMargins(8, 6, 8, 0)
        self._files = self._tab_bar(90)  # With many files the tabs scroll, so their names stay readable.
        self._files.setIconSize(QSize(18, 18))
        self._files.setAccessibleName("Your files")
        self._files.currentChanged.connect(self._open_file)
        self._add_btn = self._button("+ Add", self.browse, "link")
        self._add_btn.setToolTip("Add more files")
        row.addWidget(self._files, 1)
        row.addWidget(self._add_btn)
        layout.addLayout(row)
        self._note = QLabel()
        self._note.setWordWrap(True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._note.setStyleSheet(f"background: {WARNING_BG_COLOR}; color: {WARNING_TEXT_COLOR}; padding: 5px 12px;")
        layout.addWidget(self._note)
        self._page = PickPage()
        self._page.setMinimumWidth(380)
        self._page.words_picked.connect(self._pick_words)
        self._page.cells_picked.connect(lambda *cells: self._change(self._session.pick_cells, *cells))
        self._page.column_clicked.connect(lambda *column: self._change(self._session.toggle_column, *column))
        self._page.table_requested.connect(lambda block: self._change(self._session.take_table, block))
        self._page.titles_flipped.connect(self._flip_titles)
        layout.addWidget(self._page, 1)
        return card

    def _build_table_card(self) -> QWidget:
        card, layout = self._card()
        caption = QHBoxLayout()
        caption.setContentsMargins(12, 9, 12, 7)
        caption.setSpacing(9)
        mark = QLabel()
        mark.setPixmap(file_mark("Excel (.xlsx)").pixmap(18, 18))
        title = QLabel("Your Excel table")
        title.setStyleSheet("font-weight: 600;")
        help_text = QLabel("Click a value to see where it came from")
        help_text.setStyleSheet(f"color: {MUTED_TEXT_COLOR};")
        caption.addWidget(mark)
        caption.addWidget(title)
        caption.addWidget(help_text)
        caption.addStretch()
        layout.addLayout(caption)
        self._table = PickTable()
        self._table.setMinimumWidth(340)
        self._table.cell_clicked.connect(self._cell_clicked)
        self._table.column_renamed.connect(self._rename)
        self._table.column_removed.connect(lambda column: self._change(self._session.remove_column, column))
        self._table.row_removed.connect(lambda row: self._change(self._session.remove_row, row))
        layout.addWidget(self._table, 1)
        self._sheets = self._tab_bar()
        self._sheets.setShape(QTabBar.Shape.RoundedSouth)
        self._sheets.setElideMode(Qt.TextElideMode.ElideNone)
        self._sheets.setAccessibleName("Sheets")
        self._sheets.currentChanged.connect(self._open_sheet)
        layout.addWidget(self._sheets)
        footer = QHBoxLayout()
        footer.setContentsMargins(12, 9, 12, 10)
        self._undo_btn = self._button("Undo", self._undo)
        self._save_btn = self._button("Save to Excel", self.save, "primary")
        footer.addWidget(self._undo_btn)
        footer.addStretch()
        footer.addWidget(self._save_btn)
        layout.addLayout(footer)
        return card

    def _build_saved(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        card, layout = self._card()
        card.setFixedWidth(560)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(12)
        title = QLabel(f"<span style='color:{SUCCESS_COLOR}'>\u2713</span>&nbsp; Saved")
        title.setStyleSheet("font-size: 19px; font-weight: 600;")
        self._saved_text = QLabel()
        self._saved_text.setTextFormat(Qt.TextFormat.PlainText)
        self._saved_text.setWordWrap(True)
        self._saved_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._open_btn = self._button("Open file", self._open_saved, "primary")
        self._table_btn = self._button("Back to the table", lambda: self._show_page(self._work_page))
        self._again_btn = self._button("Start again", self._start_again)
        row = QHBoxLayout()
        for button in (self._open_btn, self._table_btn, self._again_btn):
            row.addWidget(button)
        row.addStretch()
        layout.addWidget(title)
        layout.addWidget(self._saved_text)
        layout.addLayout(row)
        outer.addStretch()
        outer.addWidget(card, alignment=Qt.AlignmentFlag.AlignHCenter)
        outer.addStretch()
        return page

    @staticmethod
    def _button(text: str, handler, kind: str = "") -> QPushButton:
        button = QPushButton(text)
        if kind:
            button.setProperty(kind, True)
        button.clicked.connect(lambda _checked=False: handler())
        return button

    @staticmethod
    def _card() -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("documentCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)
        return card, layout

    @staticmethod
    def _tab_bar(least: int = 0) -> QTabBar:
        bar = QTabBar()
        bar.setExpanding(False)
        bar.setUsesScrollButtons(True)
        bar.setDrawBase(False)
        bar.setElideMode(Qt.TextElideMode.ElideMiddle)
        bar.setStyleSheet(
            f"QTabBar::tab {{ background: transparent; color: {MUTED_TEXT_COLOR}; border: none; "
            "border-bottom: 3px solid transparent; padding: 6px 14px 6px 10px; "
            f"max-width: 220px; min-width: {least}px; }}"
            f"QTabBar::tab:selected {{ color: {SUCCESS_COLOR}; border-bottom: 3px solid {SUCCESS_COLOR}; "
            "font-weight: 600; }"
            f"QTabBar::tab:hover:!selected {{ background: {INFO_BANNER_BG_COLOR}; }}"
            f"QTabBar {{ border-bottom: 1px solid {BORDER_COLOR}; }}")
        return bar

    # Files

    def browse(self) -> None:
        if self._busy:
            return
        names, _ = QFileDialog.getOpenFileNames(self, "Choose your files", self._folder, EXTRACTION_SOURCE_FILTER)
        self.add_files(tuple(Path(name) for name in names))

    def add_files(self, paths: tuple[Path, ...]) -> None:
        """Ask for new files to be read; a file that is already open is not opened twice."""
        if self._busy or not paths:
            return
        opened = {document.path for document in self._session.documents}
        new = tuple(dict.fromkeys(path for path in paths if path.resolve() not in opened))
        if not new:
            self._status.show_message("These files are already open.")
            return
        self._folder = str(new[0].parent)
        self._status.hide_message()
        self.read_requested.emit(PickSetup(paths=new))

    @staticmethod
    def _dropped(event) -> tuple[Path, ...]:
        return tuple(Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile())

    def dragEnterEvent(self, event) -> None:
        if not self._busy and self._pages.currentWidget() is not self._saved_page and self._dropped(event):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        if not self._busy and self._pages.currentWidget() is not self._saved_page:
            event.acceptProposedAction()
            self.add_files(self._dropped(event))

    @Slot(int, int)
    def show_progress(self, done: int, total: int) -> None:
        text = f"Reading file {done + 1} of {total}..." if total > 1 else "Reading your file..."
        self._start_text.setText(text)
        self._status.show_message(text)

    @Slot(object, object)
    def show_documents(self, documents, problems) -> None:
        """Open what could be read and name every file that could not."""
        first = len(self._session.documents)
        self._session.add_documents(documents)
        if documents:
            if not first:
                self._session.open_document(0)
            self._show_page(self._work_page)
            self._refresh()
        if problems:
            self._status.show_message("\n".join(problems), True)
        else:
            self._status.hide_message()

    # Picking

    def _change(self, action, *arguments) -> None:
        """Run one session change that can be undone, and show the result."""
        if self._busy:
            return
        action(*arguments)
        self._unsaved = self._session.has_picks
        self._refresh()

    @Slot(object)
    def _pick_words(self, source: Source) -> None:
        self._change(self._session.pick_words, replace(source, document=self._session.current))

    def _flip_titles(self, block: int) -> None:
        self._unsaved = self._session.flip_titles(block) or self._unsaved
        self._refresh()

    def _cell_clicked(self, row: int, column: int) -> None:
        source = self._session.look_at(row, column)
        if source is None:
            self._session.aim_at(row, column)
        self._refresh()
        if source is not None:
            self._page.reveal(source)

    def _rename(self, column: int, name: str) -> None:
        self._session.rename_column(column, name)
        self._unsaved = True
        self._undo_btn.setEnabled(self._session.can_undo)
        self._show_hint()

    def _hint_clicked(self) -> None:
        step = guidance(self._session)
        if step.action == "empty":
            self._change(self._session.empty_looked_at)
        elif step.action == "same":
            self._change(self._session.add_same_tables)
        elif step.action == "file":
            self._open_file(step.argument)

    def _open_file(self, index: int) -> None:
        if 0 <= index < len(self._session.documents):
            self._session.open_document(index)
            self._refresh()

    def _open_sheet(self, index: int) -> None:
        if 0 <= index < len(self._session.sheets):
            self._session.open_sheet(index)
            self._refresh()

    def _undo(self) -> None:
        if self._session.can_undo:
            self._change(self._session.undo)

    def _undo_with_keys(self) -> None:
        editing = self.focusWidget()
        if isinstance(editing, QLineEdit) and editing.isUndoAvailable():
            editing.undo()
        elif self._pages.currentWidget() is self._work_page:
            self._undo()

    def _refresh(self) -> None:
        """Show the session: tabs, document, table, hint and buttons."""
        session = self._session
        used = {cell.source.document for sheet in session.sheets for row in sheet.rows for cell in row.cells if cell}
        self._fill_tabs(self._files, [document.path.stem + (_TICK if i in used else "")
                                      for i, document in enumerate(session.documents)], session.current)
        for i, document in enumerate(session.documents):
            self._files.setTabIcon(i, file_mark("PDF" if document.path.suffix.lower() == ".pdf" else "Word (.docx)"))
            self._files.setTabToolTip(i, document.name)
        self._fill_tabs(self._sheets, [sheet.name for sheet in session.sheets], session.sheet_index)
        document = session.documents[session.current]
        self._note.setText(" ".join(document.notes))
        self._note.setVisible(bool(document.notes))
        if self._page.document() is document:
            self._page.set_tints(session.tints(session.current))
        else:
            self._page.show_document(document, session.tints(session.current))
        self._table.show_sheet(session)
        self._show_hint()
        self._undo_btn.setEnabled(session.can_undo and not self._busy)
        self._save_btn.setEnabled(session.has_picks and not self._busy)

    def _show_hint(self) -> None:
        step = guidance(self._session)
        self._hint.setText(step.html)
        self._hint_btn.setText(step.label.replace("&", "&&"))
        self._hint_btn.setVisible(bool(step.action))

    @staticmethod
    def _fill_tabs(bar: QTabBar, names: list[str], current: int) -> None:
        bar.blockSignals(True)
        while bar.count() > len(names):
            bar.removeTab(bar.count() - 1)
        for index, name in enumerate(names):
            text = name.replace("&", "&&")
            if index >= bar.count():
                bar.addTab(text)
            elif bar.tabText(index) != text:
                bar.setTabText(index, text)
        bar.setCurrentIndex(current)
        bar.blockSignals(False)

    # Saving

    def save(self) -> None:
        if self._busy or not self._session.has_picks:
            return
        name = next(sheet.name for sheet in self._session.sheets if sheet.columns)
        name = "My table" if name.startswith("Sheet ") else name
        folder = self._folder or self._settings.generated_dir
        chosen, _ = QFileDialog.getSaveFileName(self, "Save to Excel", str(Path(folder) / f"{name}.xlsx"),
                                                EXTRACTION_SAVE_FILTER)
        if chosen:
            self._status.hide_message()
            self.save_requested.emit(PickSetup(
                paths=tuple(document.path for document in self._session.documents),
                sheets=tuple(sheet.copy() for sheet in self._session.sheets), destination=Path(chosen)))

    @Slot(str)
    def show_saved(self, path: str) -> None:
        self._saved_path, self._unsaved = path, False
        lines = [f"{sheet.name}: {_count(len(sheet.rows), 'row')}, {_count(len(sheet.columns), 'column')}"
                 for sheet in self._session.sheets if sheet.columns]
        self._saved_text.setText("\n".join([Path(path).name, "", *lines, "", "Your documents are not changed."]))
        self._saved_text.setToolTip(path)
        self._status.hide_message()
        self._show_page(self._saved_page)

    def _open_saved(self) -> None:
        try:
            os.startfile(self._saved_path)
        except OSError as error:
            logger.error("Could not open saved file (%s)", type(error).__name__)
            self.show_failure("Could not open the saved file. Open it from its folder.")

    # The rest of the window

    def _cancel(self) -> None:
        """The file being read is finished first, so say at once that the click has arrived."""
        self._cancel_btn.setEnabled(False)
        self._status.show_message("Cancelling...")
        self.cancel_requested.emit()

    @Slot(str)
    def show_failure(self, message: str) -> None:
        self._status.show_message(message, True)

    def show_cancelled(self) -> None:
        self._status.show_message("Cancelled.")

    def show_close_wait(self) -> None:
        self._status.show_message("Waiting for the file to be finished before closing...")

    def set_busy(self, busy: bool, action: str = "") -> None:
        """Hold everything still while a file is read or saved; only reading can be cancelled."""
        self._busy = busy
        self._cancel_btn.setVisible(busy and action == "read")
        self._cancel_btn.setEnabled(True)
        for control in (self._browse_btn, self._add_btn, self._back_btn, self._splitter, self._hint_btn,
                        self._open_btn, self._table_btn, self._again_btn):
            control.setEnabled(not busy)
        if busy and action == "save":
            self._status.show_message("Saving...")
        elif not busy:
            self._start_text.setText("One file or many. You will see each one and pick from it.")
            if self._session.documents:
                self._refresh()
        self.busy_changed.emit(busy)

    def is_busy(self) -> bool:
        return self._busy

    def has_work(self) -> bool:
        return self._unsaved

    def confirm_discard(self) -> bool:
        """Ask once before picked values are lost; keeping them is the default."""
        if not self.has_work():
            return True
        dialog = QDialog(self)
        dialog.setWindowTitle("Leave without saving")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Your table is not saved yet. Leave without saving it?"))
        leave, keep = QPushButton("Leave"), QPushButton("Keep working")
        leave.clicked.connect(dialog.accept)
        keep.clicked.connect(dialog.reject)
        leave.setAutoDefault(False)
        keep.setDefault(True)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(leave)
        row.addWidget(keep)
        layout.addLayout(row)
        keep.setFocus()
        return dialog.exec() == QDialog.DialogCode.Accepted

    def reset(self) -> None:
        """Start from an empty screen."""
        self._session = PickSession()
        self._unsaved = False
        self._saved_path = ""
        self._status.hide_message()
        self._show_page(self._start_page)

    def _start_again(self) -> None:
        if self.confirm_discard():
            self.reset()

    def _keep_split(self, *_moved) -> None:
        left, right = self._splitter.sizes()
        self._split = left / max(1, left + right)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_split()

    def _apply_split(self) -> None:
        width = self.width() - 60
        self._splitter.setSizes([round(width * self._split), round(width * (1 - self._split))])

    def _show_page(self, page: QWidget) -> None:
        self._pages.setCurrentWidget(page)
        self._steps.set_current((self._start_page, self._work_page, self._saved_page).index(page))
        self._apply_split()
