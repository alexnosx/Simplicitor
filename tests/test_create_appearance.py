"""Approved mockup affordances, without changing document processing."""
from PySide6.QtWidgets import QLabel
import pytest

from tests.test_create_screen import _screen
from tests.test_main_window_create import window


def test_numbered_cards_name_the_inputs(qtbot, isolated_profile):
    screen = _screen(qtbot, isolated_profile)
    assert screen._describe_title.text() == "1. Describe the document you need"
    assert screen._output_card.isVisible()
    assert screen._primary_btn.parentWidget() is screen._describe_page
    assert "2. Choose the output" in {label.text() for label in screen.findChildren(QLabel)}


def test_body_borders_dropdown_and_focus_styles(qtbot, isolated_profile):
    from app.config.defaults import FONT_SIZE_BODY_PT, BORDER_COLOR, PRIMARY_ACCENT_COLOR
    screen = _screen(qtbot, isolated_profile)
    assert FONT_SIZE_BODY_PT >= 11
    assert BORDER_COLOR == "#C2CEDD"
    style = screen.styleSheet()
    assert "font-size: 11pt" in style
    assert "QComboBox:focus" in style and PRIMARY_ACCENT_COLOR in style
    assert "QComboBox QAbstractItemView::item:hover" in style
    assert "QComboBox QAbstractItemView::item:selected" in style
    assert "#F2F7FF" in style and "#EAF2FF" in style


def test_template_button_chosen_clear_and_busy_states(window):
    panel = window._create_screen
    window._on_ollama_connected(["qwen3:8b"], "")
    panel.set_file_type("PowerPoint (.pptx)")
    assert panel._template_btn.property("secondary") is True
    assert panel._template_btn.property("chosen") is False
    assert not panel._clear_template_btn.isVisible()
    window._on_template_selected({}, "synthetic-template", "business_pitch")
    assert panel._template_btn.property("chosen") is True
    assert panel._template_name.text() == "Template: business_pitch"
    assert panel._clear_template_btn.isVisible()
    panel.set_busy(True)
    assert not panel._clear_template_btn.isEnabled()
    panel.set_busy(False)
    panel._clear_template_btn.click()
    assert window._loaded_template is None and not panel._template_loaded
    assert panel._template_btn.property("chosen") is False
    assert not panel._clear_template_btn.isVisible()
    assert "QPushButton[secondary='true']:hover" in panel.styleSheet()
    assert "QPushButton[secondary='true']:pressed" in panel.styleSheet()
    assert "QPushButton[secondary='true'][chosen='true']" in panel.styleSheet()


def test_another_file_type_drops_the_template(window):
    panel = window._create_screen
    panel.set_file_type("PowerPoint (.pptx)")
    window._on_template_selected({}, "synthetic-template", "business_pitch")
    assert panel._template_loaded and window._loaded_template is not None
    panel.set_file_type("PDF (.pdf)")
    assert not panel._template_loaded and window._loaded_template is None


def test_clicking_active_option_keeps_its_selected_state(qtbot, isolated_profile):
    screen = _screen(qtbot, isolated_profile)
    screen._write_option.click()
    assert screen._write_option.isChecked()
    asked = []
    screen.pick_requested.connect(lambda: asked.append(True))
    screen._pull_option.click()
    screen._pull_option.click()
    assert len(asked) == 2 and screen._write_option.isChecked()
    assert not screen._pull_option.isChecked()


@pytest.mark.parametrize("work", ["set_busy", "set_generating"])
def test_no_option_can_be_chosen_while_a_document_is_written(qtbot, isolated_profile, work):
    screen = _screen(qtbot, isolated_profile)
    asked = []
    screen.pick_requested.connect(lambda: asked.append(True))
    getattr(screen, work)(True)
    assert not screen._write_option.isEnabled() and not screen._pull_option.isEnabled()
    screen._request_pick()  # also for a click that was already on its way
    assert asked == []
    getattr(screen, work)(False)
    screen._pull_option.click()
    assert asked == [True]
