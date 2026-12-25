"""The window at its start: the create screen, the advice about models, and finished threads."""
from threading import Event

from PySide6.QtCore import Qt
import pytest

from app.config.settings import Settings


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    from app.main_window import MainWindow
    from app.services.ollama_client import OllamaClient
    def offline_start(self):
        self._ollama_client = OllamaClient("http://localhost:11434")
    monkeypatch.setattr(MainWindow, "_start_ollama_worker", offline_start)
    settings = Settings(tmp_path)
    settings.set("generated_dir", str(tmp_path / "outputs"))
    widget = MainWindow(settings)
    qtbot.addWidget(widget)
    yield widget
    widget.close()


def test_the_window_starts_on_describe(window):
    from app.widgets.create_screen import CreateScreen
    assert isinstance(window._modes.currentWidget(), CreateScreen)
    assert window._create_screen._pages.currentWidget() is window._create_screen._describe_page
    assert not window._edit_panel.isVisible()
    assert not window._create_screen._cancel_btn.isEnabled()
    assert window.width() >= 1200 and window.height() >= 800


@pytest.mark.parametrize("count,warn", [(0, True), (7_999_999_999, True),
                                       (8_000_000_000, False), (27_000_000_000, False)])
def test_selected_model_warning(window, count, warn):
    window._on_ollama_connected(["selected", "loaded"], "loaded")
    window._top_bar._model_combo.setCurrentText("selected")
    window._on_model_params_ready("selected", count)
    assert window._capability_banner.isVisible() is warn
    assert window._capability_banner._info_label.text() == (
        "Simplicitor works best with models of 8B parameters or more.")
    window._create_screen._prompt_edit.setPlainText("Write a report")
    assert window._create_screen._primary_btn.isEnabled()
    window._on_model_params_ready("loaded", 1)
    window._on_ollama_connected(["selected", "loaded"], "loaded")
    assert window._current_model == "selected"
    assert window._top_bar.current_model() == "selected"
    assert window._capability_banner.isVisible() is warn


def test_banner_dismissal_is_per_selection_and_metadata_lookup_is_queued(window, qtbot):
    with qtbot.waitSignal(window._model_params_requested) as request:
        window._on_ollama_connected(["small", "other"], "small")
    assert request.args == ["small"]
    window._on_model_params_ready("small", 1)
    window._capability_banner._dismiss_btn.click()
    window._on_model_params_ready("small", 1)
    assert not window._capability_banner.isVisible()
    window._top_bar._model_combo.setCurrentText("other")
    window._on_model_params_ready("other", 0)
    assert window._capability_banner.isVisible()


def test_empty_model_discovery_clears_the_selection_and_warning(window):
    window._on_ollama_connected(["removed-model"], "")
    window._on_model_params_ready("removed-model", 1)
    assert window._capability_banner.isVisible()
    window._on_ollama_connected([], "")
    assert window._top_bar.current_model() == ""
    assert window._current_model == "" and window._create_screen._model == ""
    assert not window._capability_banner.isVisible()


@pytest.mark.parametrize("kind", ["edit", "ollama", "pick"])
def test_thread_cleanup_keeps_gui_responsive_until_native_thread_exits(
        window, qtbot, kind):
    from types import SimpleNamespace
    from PySide6.QtCore import QThread, QTimer

    entered, release = Event(), Event()
    thread = QThread(window)
    attribute = f"_{kind}_thread"
    setattr(window, attribute, thread)
    setattr(window, f"_{kind}_worker", SimpleNamespace(action="open"))
    handler = getattr(window, f"_on_{kind}_thread_finished")
    thread.finished.connect(handler)

    def finishing():
        entered.set()
        release.wait(0.5)  # Bounded fallback makes the broken implementation fail, not hang.

    thread.finished.connect(finishing, Qt.ConnectionType.DirectConnection)
    thread.started.connect(thread.quit, Qt.ConnectionType.DirectConnection)
    thread.start()
    assert entered.wait(2)  # Its GUI cleanup is queued before the heartbeat below.
    heartbeat = []

    def acknowledge_cleanup():
        heartbeat.append(getattr(window, attribute) is thread)
        release.set()

    QTimer.singleShot(0, acknowledge_cleanup)
    try:
        qtbot.waitUntil(lambda: getattr(window, attribute) is None and bool(heartbeat),
                        timeout=5000)
    finally:
        release.set()
        thread.wait(2000) if getattr(window, attribute) is not None else None
    assert heartbeat == [True]


TOO_BIG = ("This model doesn't fully fit on your graphics card, so it may be slow. "
           "A smaller model will work better.")


def test_too_big_model_banner_follows_the_card_and_dismissal(window, qtbot):
    window._on_ollama_connected(["big", "other"], "big")
    window._on_model_params_ready("big", 27_000_000_000)
    banner = window._capability_banner
    with qtbot.waitSignal(window._card_fit_requested) as request:
        window._request_card_fit()
    assert request.args == ["big"]
    window._on_card_fit_ready("other", False)
    assert not banner.isVisible()
    window._on_card_fit_ready("big", False)
    assert banner.isVisible() and banner.text() == TOO_BIG
    window._on_card_fit_ready("big", True)
    assert not banner.isVisible()
    window._on_card_fit_ready("big", False)
    banner._dismiss_btn.click()
    window._on_card_fit_ready("big", False)
    assert not banner.isVisible()


def test_a_fitting_model_keeps_the_small_model_recommendation(window):
    window._on_ollama_connected(["small"], "small")
    window._on_model_params_ready("small", 1)
    window._on_card_fit_ready("small", True)
    assert window._capability_banner.isVisible()
    assert window._capability_banner.text() == (
        "Simplicitor works best with models of 8B parameters or more.")


@pytest.mark.parametrize("param_count", [0, 1])
def test_size_warning_returns_after_the_model_fits_again(window, param_count):
    window._on_ollama_connected(["small"], "small")
    window._on_model_params_ready("small", param_count)
    window._on_card_fit_ready("small", False)
    assert window._capability_banner.text() == TOO_BIG
    window._on_card_fit_ready("small", True)
    assert window._capability_banner.isVisible()
    assert window._capability_banner.text() == (
        "Simplicitor works best with models of 8B parameters or more.")
