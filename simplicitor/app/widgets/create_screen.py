"""The Create workspace: write a new document from a description, or go on to the pick screen."""
import logging
import os
from pathlib import Path

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import (
    QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
    QScrollArea, QStackedWidget, QVBoxLayout, QWidget,
)
from PySide6.QtGui import QFont

from app.config.defaults import (
    GENERATE_FILE_TYPES, MAX_PROMPT_CHARS, FONT_SIZE_BODY_PT,
    PROMPT_COMPLEXITY_THRESHOLD_CHARS, PROMPT_PLACEHOLDERS, STYLING_KEYWORDS, TEMPLATE_FILE_TYPE,
    APP_FONT_FAMILY, MUTED_TEXT_COLOR, SUCCESS_COLOR, SUCCESS_BG_COLOR,
)
from app.config.settings import Settings
from app.config.styles import workspace_styles
from app.widgets.choice_button import ChoiceButton
from app.widgets.elided_label import ElidedLabel
from app.widgets.file_type_picker import FileTypePicker, file_mark
from app.widgets.status_banner import StatusBanner
from app.widgets.step_indicator import StepIndicator

logger = logging.getLogger(__name__)
STEPS = ["Describe", "Save"]


class CreateScreen(QWidget):
    """Emit work requests and display results supplied by GUI-thread slots."""

    generate_requested = Signal(str, str, str)
    template_requested = Signal()
    pick_requested = Signal()
    template_cleared = Signal()
    file_type_changed = Signal(str)
    retry_requested = Signal()
    busy_changed = Signal(bool)

    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._save_dir = settings.generated_dir
        self._busy = self._generating = self._connected = False
        self._model = ""
        self._model_is_small = self._template_loaded = False
        self._last_generated_path = ""
        self.setObjectName("createWorkspace")
        self.setFont(QFont(APP_FONT_FAMILY, FONT_SIZE_BODY_PT))
        self.setStyleSheet(workspace_styles())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        heading = QHBoxLayout()
        title = QLabel("Create new")
        title.setStyleSheet("font-size: 22px; font-weight: 600;")
        self._caption = QLabel("What would you like to work on?")
        self._caption.setStyleSheet(f"color: {MUTED_TEXT_COLOR};")
        heading.addWidget(title)
        heading.addWidget(self._caption)
        heading.addStretch()
        self._local_label = QLabel("Local processing")
        self._local_label.setObjectName("localProcessing")
        self._local_label.setStyleSheet(f"background: {SUCCESS_BG_COLOR}; color: {SUCCESS_COLOR}; "
                                       "padding: 5px 10px; border-radius: 12px;")
        heading.addWidget(self._local_label)
        options = QHBoxLayout()
        self._write_option = ChoiceButton("Write a new document",
            "Word, PDF, PowerPoint or Excel, from a description.", file_mark("Word (.docx)"))
        self._pull_option = ChoiceButton("Pull information into Excel",
            "Select what you need in your Word files and PDFs.", file_mark("Excel (.xlsx)"))
        self._route_buttons = QButtonGroup(self)
        for button in (self._write_option, self._pull_option):
            button.setProperty("route", True)
            button.setCheckable(True)
            self._route_buttons.addButton(button)
            options.addWidget(button, 1)
        self._write_option.setChecked(True)
        self._pull_option.clicked.connect(self._request_pick)
        self._steps = StepIndicator()
        self._steps.set_steps(STEPS)
        self._pages = QStackedWidget()
        self._describe_page = self._build_describe_page()
        self._saved_page = self._build_saved_page()
        self._pages.addWidget(self._describe_page)
        self._pages.addWidget(self._saved_page)
        self._status = StatusBanner()
        self._cancel_btn = QPushButton("Cancel")  # Writing cannot be cancelled, so it stays off.
        self._cancel_btn.setEnabled(False)
        footer = QHBoxLayout()
        footer.addWidget(self._status, stretch=1)
        footer.addStretch()
        footer.addWidget(self._cancel_btn)
        layout.addLayout(heading)
        layout.addLayout(options)
        layout.addWidget(self._steps)
        layout.addWidget(self._pages, stretch=1)
        layout.addLayout(footer)
        self._prompt_edit.textChanged.connect(self._prompt_edited)
        self._file_type_picker.changed.connect(self._type_changed)
        self._update_placeholder()
        self._refresh()

    def _request_pick(self) -> None:
        """The card opens the pick screen; this screen stays on what it was doing."""
        self._write_option.setChecked(True)
        if not (self._busy or self._generating):
            self.pick_requested.emit()

    @staticmethod
    def _card() -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("documentCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)
        return card, layout

    @staticmethod
    def _card_title(text: str) -> QLabel:
        label = QLabel(text)
        label.setProperty("cardTitle", True)
        return label

    def _build_describe_page(self) -> QWidget:
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(12)
        self._describe_scroll = QScrollArea()
        self._describe_scroll.setWidgetResizable(True)
        self._describe_scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        row = QHBoxLayout(body)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        self._describe_scroll.setWidget(body)
        page_layout.addWidget(self._describe_scroll, 1)
        self._describe_actions = QHBoxLayout()
        page_layout.addLayout(self._describe_actions)
        self._description_card, column = self._card()
        self._describe_title = self._card_title("1. Describe the document you need")
        column.addWidget(self._describe_title)
        self._prompt_label = QLabel("Description")
        column.addWidget(self._prompt_label)
        self._prompt_edit = QPlainTextEdit()
        self._prompt_edit.setMinimumHeight(96)
        self._prompt_edit.setMaximumHeight(140)
        column.addWidget(self._prompt_edit)
        self._writing_help = QLabel("Be specific about the content, sections and length.")
        column.addWidget(self._writing_help)
        self._description_note = QLabel("Only your description is used.")
        column.addWidget(self._description_note)
        self._tip_label = QLabel(
            "Tip: Your model works best with short, clear prompts. "
            "Consider simplifying your request for better results.")
        self._tip_label.setWordWrap(True)
        column.addWidget(self._tip_label)
        self._disconnected_label = QLabel(
            "Simplicitor cannot find your AI engine.\nPlease start Ollama and click Retry.")
        self._disconnected_label.setWordWrap(True)
        self._retry_btn = QPushButton("Retry")
        self._retry_btn.clicked.connect(self.retry_requested)
        column.addWidget(self._disconnected_label)
        column.addWidget(self._retry_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        column.addStretch()

        self._output_card, output = self._card()
        output.addWidget(self._card_title("2. Choose the output"))
        output.addWidget(QLabel("File type"))
        self._file_type_picker = FileTypePicker()
        output.addWidget(self._file_type_picker)
        self._template_btn = QPushButton("Use a template")
        self._template_btn.setProperty("secondary", True)
        self._template_btn.setProperty("chosen", False)
        self._template_btn.clicked.connect(self.template_requested)
        self._template_name = QLabel()
        self._template_name.setWordWrap(True)
        self._template_name.setTextFormat(Qt.TextFormat.PlainText)
        self._clear_template_btn = QPushButton("Clear")
        self._clear_template_btn.setProperty("link", True)
        self._clear_template_btn.clicked.connect(self._clear_template)
        selected = QHBoxLayout()
        selected.addWidget(self._template_btn)
        selected.addWidget(self._template_name, 1)
        selected.addWidget(self._clear_template_btn)
        output.addLayout(selected)
        self._save_folder = QWidget()
        save = QVBoxLayout(self._save_folder)
        save.setContentsMargins(0, 0, 0, 0)
        save.addWidget(QLabel("Save to"))
        self._folder_label = ElidedLabel(self._save_dir)
        self._change_folder_btn = QPushButton("Change")
        self._change_folder_btn.setProperty("link", True)
        self._change_folder_btn.clicked.connect(self._browse_save_dir)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self._folder_label, 1)
        folder_row.addWidget(self._change_folder_btn)
        save.addLayout(folder_row)
        output.addWidget(self._save_folder)
        output.addStretch()
        self._primary_btn = QPushButton("Create file")
        self._primary_btn.setProperty("primary", True)
        self._primary_btn.clicked.connect(self._primary_clicked)
        self._describe_actions.addWidget(self._primary_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        self._describe_actions.addStretch()
        # Describe shares its height with the two-row header and the two options.
        # Keep the normal desktop cards complete; smaller windows can still scroll.
        for card_layout in (column, output):
            card_layout.setContentsMargins(20, 10, 20, 10)
            card_layout.setSpacing(6)
        row.addWidget(self._description_card, 65)
        row.addWidget(self._output_card, 35)
        return page

    def _build_saved_page(self) -> QWidget:
        page, layout = self._card()
        self._saved_label = QLabel()
        self._saved_label.setTextFormat(Qt.TextFormat.PlainText)
        self._saved_label.setWordWrap(True)
        self._saved_label.setStyleSheet(
            f"background: {SUCCESS_BG_COLOR}; color: {SUCCESS_COLOR}; padding: 12px;")
        self._open_file_btn = QPushButton("Open file")
        self._open_file_btn.setProperty("primary", True)
        self._open_file_btn.clicked.connect(self._on_open_file)
        self._another_btn = QPushButton("Create another file")
        self._another_btn.clicked.connect(self._start_another)
        actions = QHBoxLayout()
        actions.addWidget(self._open_file_btn)
        actions.addWidget(self._another_btn)
        actions.addStretch()
        layout.addWidget(self._saved_label)
        layout.addLayout(actions)
        layout.addStretch()
        return page

    def _start_another(self) -> None:
        if self._busy:
            return
        self._prompt_edit.clear()
        self.set_template_loaded(False)
        self.set_file_type(GENERATE_FILE_TYPES[0])
        self._last_generated_path = ""
        self._pages.setCurrentWidget(self._describe_page)
        self._steps.set_current(0)
        self._caption.setText("What would you like to work on?")
        self.clear_status()
        self._refresh()

    def _prompt_edited(self) -> None:
        text = self._prompt_edit.toPlainText()
        if len(text) > MAX_PROMPT_CHARS:
            position = self._prompt_edit.textCursor().position()
            self._prompt_edit.blockSignals(True)
            self._prompt_edit.setPlainText(text[:MAX_PROMPT_CHARS])
            cursor = self._prompt_edit.textCursor()
            cursor.setPosition(min(position, MAX_PROMPT_CHARS))
            self._prompt_edit.setTextCursor(cursor)
            self._prompt_edit.blockSignals(False)
        self._refresh()

    def _type_changed(self, _display_name: str) -> None:
        self._update_placeholder()
        self.file_type_changed.emit(self.file_type())
        self._refresh()

    def _update_placeholder(self) -> None:
        """Hint at the chosen file type."""
        self._prompt_edit.setPlaceholderText(PROMPT_PLACEHOLDERS.get(self.file_type(), ""))

    def file_type(self) -> str:
        """Return the existing backend type label, independently of display text."""
        return self._file_type_picker.file_type()

    def set_file_type(self, label: str) -> None:
        """Select a backend type while preserving the ordinary change signal."""
        self._file_type_picker.set_file_type(label)

    def set_model(self, model: str) -> None:
        """Remember the selected local model; writing needs one."""
        self._model = model
        self._refresh()

    def set_ollama_connected(self, connected: bool) -> None:
        """Gate model requests while retaining the description and saved results."""
        self._connected = connected
        self._refresh()

    def set_busy(self, busy: bool) -> None:
        """Freeze the inputs while a document is written."""
        self._busy = busy
        for control in self._setup_controls():
            control.setEnabled(not busy)
        self.busy_changed.emit(busy)
        self._refresh()

    def _setup_controls(self) -> tuple:
        return (self._write_option, self._pull_option,
                self._prompt_edit, self._file_type_picker,
                self._change_folder_btn, self._template_btn, self._clear_template_btn,
                self._retry_btn, self._primary_btn, self._open_file_btn, self._another_btn)

    def set_generating(self, in_progress: bool) -> None:
        """Display generation progress without allowing a duplicate request."""
        self._generating = in_progress
        if in_progress and self._pages.currentWidget() is self._saved_page:
            self._pages.setCurrentWidget(self._describe_page)
        self._refresh()

    @Slot(str)
    @Slot(str, bool)
    @Slot(str, bool, str, str)
    def show_status(self, message: str, is_error: bool = False,
                    secondary: str = "", tooltip: str = "") -> None:
        """Show sanitized status text and an optional user-visible output label."""
        self._status.show_message(message, is_error, secondary, tooltip)

    def clear_status(self) -> None:
        """Hide status from the preceding action."""
        self._status.hide_message()

    def clear_prompt(self) -> None:
        """Clear instructions after successful generation."""
        self._prompt_edit.clear()

    def set_model_small(self, is_small: bool) -> None:
        """Keep the existing non-blocking short-prompt hint."""
        self._model_is_small = is_small
        self._refresh()

    def set_template_loaded(self, loaded: bool, name: str = "") -> None:
        """Reflect the selected PowerPoint template without changing its engine."""
        self._template_loaded = loaded
        self._template_name.setText("Template: " + (name or "selected") if loaded else "")
        self._template_btn.setProperty("chosen", loaded)
        self._template_btn.style().unpolish(self._template_btn)
        self._template_btn.style().polish(self._template_btn)
        self._refresh()

    def _clear_template(self) -> None:
        if not self._busy and not self._generating:
            self.set_template_loaded(False)
            self.template_cleared.emit()

    def show_open_file_btn(self, path: str) -> None:
        """Show the saved-file page and retain its path for the explicit Open action."""
        self._last_generated_path = path
        self._saved_label.setText("Saved: " + Path(path).name)
        self._pages.setCurrentWidget(self._saved_page)
        self._steps.set_current(1)
        self._caption.setText("Your file is ready.")

    def _on_open_file(self) -> None:
        if self._last_generated_path:
            try:
                os.startfile(self._last_generated_path)
            except OSError as exc:
                logger.error("Could not open saved file (%s)", type(exc).__name__)
                self.show_status("Could not open the saved file. Open it from its folder.", True)

    def _browse_save_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Save to folder", self._save_dir)
        if chosen:
            self._save_dir = chosen
            self._folder_label.setText(chosen)

    def _refresh(self) -> None:
        idle = not (self._busy or self._generating)
        online = self._connected and bool(self._model)
        text = self._prompt_edit.toPlainText()
        for button in (self._write_option, self._pull_option):
            button.setEnabled(idle)
        self._file_type_picker.setEnabled(idle)
        self._retry_btn.setVisible(not self._connected)
        self._disconnected_label.setVisible(not self._connected)
        self._primary_btn.setText("Creating..." if self._generating else "Create file")
        self._primary_btn.setEnabled(idle and online and bool(text.strip()))
        is_ppt = self.file_type() == TEMPLATE_FILE_TYPE
        self._template_btn.setVisible(is_ppt)
        self._template_btn.setEnabled(is_ppt and idle and online)
        self._template_name.setVisible(is_ppt and self._template_loaded)
        self._clear_template_btn.setVisible(is_ppt and self._template_loaded)
        self._tip_label.setVisible(self._model_is_small and (
            len(text) > PROMPT_COMPLEXITY_THRESHOLD_CHARS
            or any(keyword in text.lower() for keyword in STYLING_KEYWORDS)))

    def _primary_clicked(self) -> None:
        if self._primary_btn.isEnabled():
            self.generate_requested.emit(self.file_type(), self._save_dir,
                                         self._prompt_edit.toPlainText().strip())
