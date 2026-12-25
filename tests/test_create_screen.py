"""Writing a new document: the description, the output, and what each state allows."""
from app.config.defaults import MAX_PROMPT_CHARS, PROMPT_PLACEHOLDERS


def _screen(qtbot, isolated_profile):
    from app.widgets.create_screen import CreateScreen
    screen = CreateScreen(isolated_profile)
    qtbot.addWidget(screen)
    screen.set_model("qwen3:8b")
    screen.set_ollama_connected(True)
    return screen


def test_step_indicator_keeps_state_and_layout(qtbot):
    from app.widgets.step_indicator import StepIndicator
    steps = StepIndicator()
    qtbot.addWidget(steps)
    steps.set_steps(["Add files", "Select", "Save"])
    steps.set_current(1)
    steps.set_steps(["Add files", "Select", "Save"])  # the same steps: no reset
    assert steps.current() == 1
    assert [label.text() for label in steps._labels] == ["Add files", "Select", "Save"]
    count = steps._layout.count()
    steps.set_steps(["Describe", "Save"])
    steps.set_steps(["Add files", "Select", "Save"])
    assert steps._layout.count() == count  # no accumulating stretches
    assert steps.current() == 0
    assert steps._labels[0].property("current") is True


def test_all_types_and_create_file_uses_chosen_folder(qtbot, isolated_profile, tmp_path):
    screen = _screen(qtbot, isolated_profile)
    assert [button._title_label.text() for button in screen._file_type_picker._buttons.values()] == [
        "Word", "PDF", "Excel", "PowerPoint"]
    assert screen._primary_btn.text() == "Create file"
    screen._save_dir = str(tmp_path / "chosen")
    screen._prompt_edit.setPlainText("A one-page project summary")
    screen.set_file_type("PDF (.pdf)")
    with qtbot.waitSignal(screen.generate_requested) as blocker:
        screen._primary_btn.click()
    assert blocker.args == ["PDF (.pdf)", str(tmp_path / "chosen"), "A one-page project summary"]


def test_busy_freezes_setup_and_reports(qtbot, isolated_profile):
    screen = _screen(qtbot, isolated_profile)
    screen._prompt_edit.setPlainText("A summary")
    with qtbot.waitSignal(screen.busy_changed) as blocker:
        screen.set_busy(True)
    assert blocker.args == [True]
    assert not screen._prompt_edit.isEnabled() and not screen._primary_btn.isEnabled()
    screen.set_busy(False)
    assert screen._prompt_edit.isEnabled() and screen._primary_btn.isEnabled()


def test_no_button_offers_to_cancel(qtbot, isolated_profile):
    """Writing cannot be cancelled, so the screen does not say it can."""
    from PySide6.QtWidgets import QPushButton
    screen = _screen(qtbot, isolated_profile)
    assert "Cancel" not in {button.text() for button in screen.findChildren(QPushButton)}


def test_writing_shows_on_the_button_and_leaves_the_saved_page(qtbot, isolated_profile):
    screen = _screen(qtbot, isolated_profile)
    screen._prompt_edit.setPlainText("A summary")
    screen.show_open_file_btn("summary.docx")
    screen.set_generating(True)
    assert screen._pages.currentWidget() is screen._describe_page
    assert screen._primary_btn.text() == "Creating..." and not screen._primary_btn.isEnabled()
    asked = []
    screen.generate_requested.connect(lambda *args: asked.append(args))
    screen._primary_clicked()  # also for a click that was already on its way
    assert asked == []
    screen.set_generating(False)
    assert screen._primary_btn.text() == "Create file" and screen._primary_btn.isEnabled()


def test_writing_needs_a_connection_a_model_and_a_description(qtbot, isolated_profile):
    screen = _screen(qtbot, isolated_profile)
    assert not screen._primary_btn.isEnabled()
    screen._prompt_edit.setPlainText("A summary")
    assert screen._primary_btn.isEnabled() and not screen._retry_btn.isVisible()
    screen.set_ollama_connected(False)
    assert not screen._primary_btn.isEnabled()
    assert screen._retry_btn.isVisible() and screen._disconnected_label.isVisible()
    assert screen._pull_option.isEnabled()  # picking needs no AI
    screen.set_ollama_connected(True)
    screen.set_model("")
    assert not screen._primary_btn.isEnabled()
    screen.set_model("qwen3:8b")
    assert screen._primary_btn.isEnabled()
    assert screen._prompt_edit.toPlainText() == "A summary"


def test_a_long_description_is_cut_at_the_limit(qtbot, isolated_profile):
    screen = _screen(qtbot, isolated_profile)
    screen._prompt_edit.setPlainText("x" * (MAX_PROMPT_CHARS + 50))
    assert screen._prompt_edit.toPlainText() == "x" * MAX_PROMPT_CHARS


def test_show_status_accepts_secondary_and_tooltip(qtbot, isolated_profile):
    screen = _screen(qtbot, isolated_profile)
    screen.show_status("Saved", False, "summary.pdf", "C:/out/summary.pdf")
    assert screen._status.text() == "Saved" and not screen._status.isHidden()
    screen.clear_status()
    assert screen._status.isHidden()


def test_saved_page_and_start_another_preserve_folder(qtbot, isolated_profile, tmp_path):
    screen = _screen(qtbot, isolated_profile)
    screen._save_dir = str(tmp_path / "chosen")
    screen._prompt_edit.setPlainText("A synthetic summary")
    screen.set_file_type("PDF (.pdf)")
    screen.show_open_file_btn(str(tmp_path / "summary.pdf"))
    assert screen._pages.currentWidget() is screen._saved_page
    assert screen._steps.current() == 1
    assert screen._saved_label.text() == "Saved: summary.pdf"
    screen._another_btn.click()
    assert screen._pages.currentWidget() is screen._describe_page
    assert screen._prompt_edit.toPlainText() == ""
    assert screen.file_type() == "Word (.docx)"
    assert screen._save_dir == str(tmp_path / "chosen")
    assert screen._steps.current() == 0


def test_the_hint_follows_the_file_type(qtbot, isolated_profile):
    screen = _screen(qtbot, isolated_profile)
    for label in ("Excel (.xlsx)", "Word (.docx)"):
        screen.set_file_type(label)
        assert screen._prompt_edit.placeholderText() == PROMPT_PLACEHOLDERS[label]
