"""The card opens the pick screen, no AI is needed, and nothing picked is lost by accident."""
from threading import Event

import pytest
from docx import Document
from openpyxl import load_workbook
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QDialog, QFileDialog

from app.workers import pick_worker
from picking.session import Source


@pytest.fixture
def window(qtbot, isolated_profile):
    from app.main_window import MainWindow
    win = MainWindow(isolated_profile)
    # Closing with picks asks first; the test's own picks may go.
    qtbot.addWidget(win, before_close_func=lambda w: w._pick_page.reset())
    return win


@pytest.fixture
def word(tmp_path):
    document = Document()
    document.add_paragraph("Salariat: Exemplu Ana, din Ploiești.")
    path = tmp_path / "Contract.docx"
    document.save(path)
    return path


def _idle(window, qtbot):
    qtbot.waitUntil(lambda: window._pick_thread is None, timeout=10000)


def _open(window, qtbot, path):
    window._create_screen._pull_option.click()
    window._pick_page.add_files((path,))
    _idle(window, qtbot)


def _pick(window):
    window._pick_page._pick_words(Source(0, 0, 10, 21))


def test_the_card_opens_the_screen_without_ollama(window, qtbot, word):
    assert not window._create_screen._connected
    _open(window, qtbot, word)
    page = window._pick_page
    assert window._modes.currentWidget() is page and page._pages.currentWidget() is page._work_page
    assert window._top_bar._create_mode_btn.isChecked()
    assert window._extraction_thread is None and window._create_screen.route() == "write"
    _pick(window)
    assert page._session.cell(0, 0).text == "Exemplu Ana"


def test_the_footer_says_that_no_ai_is_used(window):
    window._on_model_changed("synthetic:8b")
    before = window._footer_privacy.text(), window._footer_model.text()
    window._show_mode("pick")
    assert window._footer_model.text() == "No AI is used on this screen"
    assert window._footer_privacy.text() == "Your documents stay on your computer and are never changed."
    window._on_model_changed("other:8b")
    assert window._footer_model.text() == "No AI is used on this screen"
    window._show_mode("create")
    assert (window._footer_privacy.text(), window._footer_model.text()) == (before[0], "other:8b")


def test_the_advice_about_ai_models_is_not_shown_here(window):
    window.show()
    window._current_model = "synthetic:3b"
    window._on_model_params_ready("synthetic:3b", 3_000_000_000)
    assert window._capability_banner.isVisible()
    window._show_mode("pick")
    assert not window._capability_banner.isVisible()
    window._show_mode("create")
    assert window._capability_banner.isVisible()


def test_going_back_keeps_write_as_it_was(window):
    window._create_screen._prompt_edit.setPlainText("A letter")
    window._create_screen._pull_option.click()
    window._pick_page._back_btn.click()
    assert window._modes.currentWidget() is window._create_screen
    assert window._create_screen._write_option.isChecked() and not window._create_screen._pull_option.isChecked()
    assert window._create_screen._prompt_edit.toPlainText() == "A letter"


@pytest.mark.parametrize("leave", ["_back_btn", "create", "edit"])
def test_leaving_with_picks_asks_first(window, qtbot, word, monkeypatch, leave):
    _open(window, qtbot, word)
    _pick(window)
    answers = [QDialog.DialogCode.Rejected, QDialog.DialogCode.Accepted]
    monkeypatch.setattr(QDialog, "exec", lambda self: answers.pop(0))
    button = {"create": window._top_bar._create_mode_btn, "edit": window._top_bar._edit_mode_btn}.get(
        leave, window._pick_page._back_btn)
    button.click()
    assert window._modes.currentWidget() is window._pick_page and window._pick_page._session.has_picks
    assert window._top_bar._create_mode_btn.isChecked()
    button.click()
    expected = window._edit_page if leave == "edit" else window._create_screen
    assert window._modes.currentWidget() is expected and answers == []
    assert not window._pick_page._session.documents


def test_saving_runs_in_the_background(window, qtbot, word, tmp_path, monkeypatch):
    _open(window, qtbot, word)
    _pick(window)
    out = tmp_path / "out.xlsx"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(out), ""))
    window._pick_page._save_btn.click()
    assert window._pick_thread is not None and not window._top_bar._edit_mode_btn.isEnabled()
    _idle(window, qtbot)
    assert load_workbook(out).active["A2"].value == "Exemplu Ana"
    assert window._top_bar._edit_mode_btn.isEnabled() and not window._pick_page.has_work()


def _held(monkeypatch, name, result=None, error=None):
    """Hold a worker step until the test lets it go."""
    started, release = Event(), Event()
    real = getattr(pick_worker, name)

    def held(*args, **kwargs):
        started.set()
        assert release.wait(10)
        if error is not None:
            raise error
        return real(*args, **kwargs)
    monkeypatch.setattr(pick_worker, name, held)
    return started, release


def test_reading_can_be_cancelled(window, qtbot, word, monkeypatch):
    started, release = _held(monkeypatch, "read_documents")
    window._create_screen._pull_option.click()
    window._pick_page.add_files((word,))
    assert started.wait(5) and window._operation_busy()
    window._show_mode("edit")
    assert window._modes.currentWidget() is window._pick_page
    window._pick_page._cancel_btn.click()
    release.set()
    _idle(window, qtbot)
    assert not window._pick_page._session.documents and window._pick_page._status.text() == "Cancelled."


def test_closing_while_reading_cancels_it(window, qtbot, word, monkeypatch):
    started, release = _held(monkeypatch, "read_documents")
    window._create_screen._pull_option.click()
    window._pick_page.add_files((word,))
    assert started.wait(5)
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted() and window._pick_worker._cancel.is_set()
    release.set()
    qtbot.waitUntil(lambda: not window.isVisible(), timeout=10000)
    assert window._pick_thread is None


@pytest.mark.parametrize("leave", [True, False])
def test_closing_while_a_second_file_is_read_asks_about_the_picks(window, qtbot, word, monkeypatch, leave):
    _open(window, qtbot, word)
    _pick(window)
    release, real, asked = Event(), pick_worker.read_documents, []

    def slow(*args, **kwargs):
        release.wait(10)
        return real(*args, **kwargs)
    monkeypatch.setattr(pick_worker, "read_documents", slow)
    answer = QDialog.DialogCode.Accepted if leave else QDialog.DialogCode.Rejected
    monkeypatch.setattr(QDialog, "exec", lambda dialog: asked.append(dialog.windowTitle()) or answer)
    window._pick_page.add_files((word,))
    window.show()
    window.close()
    release.set()
    _idle(window, qtbot)
    assert asked == ["Leave without saving"]
    if leave:
        qtbot.waitUntil(lambda: not window.isVisible(), timeout=10000)
    else:
        assert window.isVisible() and window._pick_page._session.cell(0, 0).text == "Exemplu Ana"


def test_closing_while_saving_finishes_the_file(window, qtbot, word, tmp_path, monkeypatch):
    _open(window, qtbot, word)
    _pick(window)
    started, release = _held(monkeypatch, "write_workbook")
    out = tmp_path / "out.xlsx"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(out), ""))
    window._pick_page._save_btn.click()
    assert started.wait(5)
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted() and "before closing" in window._pick_page._status.text()
    release.set()
    qtbot.waitUntil(lambda: not window.isVisible(), timeout=10000)
    assert out.exists()


def test_a_failed_save_keeps_the_window_open(window, qtbot, word, tmp_path, monkeypatch):
    from picking.models import PickError
    _open(window, qtbot, word)
    _pick(window)
    started, release = _held(monkeypatch, "write_workbook", error=PickError("The file could not be saved."))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(tmp_path / "out.xlsx"), ""))
    window._pick_page._save_btn.click()
    assert started.wait(5)
    window.closeEvent(QCloseEvent())
    release.set()
    _idle(window, qtbot)
    qtbot.waitUntil(lambda: window._ollama_thread is not None and not window._ollama_stop_pending, timeout=10000)
    assert window.isVisible() and not window._closing and window._pick_page._session.has_picks
    assert "could not be saved" in window._pick_page._status.text()


def test_closing_with_picks_asks_once(window, qtbot, word, monkeypatch):
    _open(window, qtbot, word)
    _pick(window)
    answers = [QDialog.DialogCode.Rejected, QDialog.DialogCode.Accepted]
    monkeypatch.setattr(QDialog, "exec", lambda self: answers.pop(0))
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted() and not window._closing and window._ollama_thread is not None
    window.close()
    qtbot.waitUntil(lambda: not window.isVisible(), timeout=10000)
    assert answers == []
