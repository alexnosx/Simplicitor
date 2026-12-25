# tests/test_main_window_modes.py
import pytest


@pytest.fixture
def window(qtbot, isolated_profile):
    from app.main_window import MainWindow
    win = MainWindow(isolated_profile)
    qtbot.addWidget(win)
    return win


def test_two_modes_switch_and_return(window):
    from app.widgets.create_screen import CreateScreen
    from app.widgets.edit_screen import EditScreen
    assert isinstance(window._modes.currentWidget(), CreateScreen)
    window._top_bar._edit_mode_btn.click()
    assert isinstance(window._modes.currentWidget(), EditScreen)
    window._top_bar._create_mode_btn.click()
    assert isinstance(window._modes.currentWidget(), CreateScreen) and window._top_bar.mode() == "create"


def test_generation_starts_exactly_one_request(window, monkeypatch):
    started = []
    monkeypatch.setattr(window, "_on_generate_requested", lambda *args: started.append(args))
    window._connect_create_screen()
    screen = window._create_screen
    screen.set_model("qwen3:8b")
    screen.set_ollama_connected(True)
    screen._prompt_edit.setPlainText("Summary")
    screen._primary_btn.click()
    assert len(started) == 1


def test_busy_blocks_mode_switch(window):
    window._create_screen.set_busy(True)
    assert not window._top_bar._edit_mode_btn.isEnabled()
    assert not window._top_bar._settings_btn.isEnabled()
    window._show_mode("edit")
    assert window._modes.currentWidget() is window._create_screen
    window._create_screen.set_busy(False)
    assert window._top_bar._edit_mode_btn.isEnabled()
    assert window._top_bar._settings_btn.isEnabled()


def test_step_labels_fit_at_screenshot_size(window, qapp):
    from PySide6.QtGui import QFont
    from app.config.defaults import APP_FONT_FAMILY, FONT_SIZE_BODY_PT

    original_font = qapp.font()
    try:
        qapp.setFont(QFont(APP_FONT_FAMILY, FONT_SIZE_BODY_PT))
        window.resize(1280, 800)
        steps = window._create_screen._steps
        assert [label.text() for label in steps._labels] == ["Describe", "Save"]
        for index in range(2):
            steps.set_current(index)
            qapp.processEvents()
            label = steps._labels[index]
            assert label.width() >= label.fontMetrics().horizontalAdvance(label.text()) + 4
    finally:
        qapp.setFont(original_font)


def test_idle_cancel_is_a_compact_button(window):
    assert window._create_screen._cancel_btn.width() < 200


@pytest.mark.parametrize("mode", ["create", "edit"])
def test_mode_text_has_room_for_button_padding(window, qapp, mode):
    window._show_mode(mode)
    qapp.processEvents()
    button = (window._top_bar._edit_mode_btn if mode == "edit"
              else window._top_bar._create_mode_btn)
    assert button.width() >= button.fontMetrics().horizontalAdvance(button.text()) + 24


@pytest.mark.parametrize("page_name", ["_describe_page", "_saved_page"])
def test_card_label_background_is_not_the_central_grey(window, qapp, page_name):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QFrame, QLabel
    from app.config.defaults import BACKGROUND_COLOR

    screen = window._create_screen
    screen._pages.setCurrentWidget(getattr(screen, page_name))
    if page_name == "_saved_page":
        screen.show_open_file_btn("synthetic.xlsx")
    window.resize(1280, 800)
    qapp.processEvents()
    image = window.grab().toImage()
    count = 0
    for card in screen.findChildren(QFrame):
        if card.objectName() != "documentCard" or not card.isVisible():
            continue
        for label in card.findChildren(QLabel):
            if not label.isVisible() or not label.text():
                continue
            corner = label.mapTo(window, QPoint(label.width() - 2, label.height() - 2))
            assert image.pixelColor(corner).name().lower() != BACKGROUND_COLOR.lower(), (
                label.text())
            count += 1
    assert count > 0


@pytest.mark.parametrize("accepted", [True, False])
def test_settings_changes_model_only_on_save(window, monkeypatch, accepted):
    from PySide6.QtWidgets import QDialog
    import app.main_window as main_window

    window._on_ollama_connected(["qwen3:8b", "llama3.1:8b"], "qwen3:8b")

    class Dialog:
        def __init__(self, settings, parent, models, current_model):
            assert models == ["qwen3:8b", "llama3.1:8b"]
            assert current_model == "qwen3:8b"

        def exec(self):
            return QDialog.DialogCode.Accepted if accepted else QDialog.DialogCode.Rejected

        def selected_model(self):
            return "llama3.1:8b"

    monkeypatch.setattr(main_window, "SettingsDialog", Dialog)
    window._open_settings()
    expected = "llama3.1:8b" if accepted else "qwen3:8b"
    assert window._current_model == expected
    assert window._create_screen._model == expected

