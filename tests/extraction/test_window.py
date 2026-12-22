"""Long files use a larger window only when the model stays on the graphics card."""
from threading import Event

import pytest

from extraction.models import ColumnSpec, ExtractionProfile, SourceDocument, SourceUnit
from extraction.window import fit_window

COLUMNS = (ColumnSpec("id", "ID", "Identifier"),)


class Client:
    def __init__(self, limit=262144, on_card=(32768, 65536)):
        self.limit, self.on_card, self.loaded = limit, on_card, []

    def get_context_length(self, model):
        return self.limit

    def load_on_card(self, model, window):
        self.loaded.append(window)
        return window in self.on_card


def _document(tmp_path, characters, name="one"):
    units = tuple(SourceUnit(f"{name}#p:{i}", "x" * 1000, "paragraph", i, f"{name}#p:{i}")
                  for i in range(characters // 1000))
    return SourceDocument(name, tmp_path / name, name, units, 1)


def _fit(tmp_path, characters, client, cancel=None):
    return fit_window((_document(tmp_path, characters),), COLUMNS, "", ExtractionProfile("m"),
                      client, cancel or Event())


def test_short_files_keep_the_standard_window_without_asking_ollama(tmp_path):
    client = Client()
    assert _fit(tmp_path, 5000, client) == ExtractionProfile("m") and client.loaded == []


@pytest.mark.parametrize("characters,window", [(40000, 32768), (100000, 65536), (400000, 65536)])
def test_long_files_use_the_smallest_window_that_holds_them(tmp_path, characters, window):
    client = Client()
    profile = _fit(tmp_path, characters, client)
    assert profile.options["num_ctx"] == window and client.loaded == [window]
    assert profile.timeout == 300 and profile.options["num_predict"] == 4096


def test_a_window_that_does_not_fit_the_card_steps_down(tmp_path):
    client = Client(on_card=(32768,))
    assert _fit(tmp_path, 100000, client).options["num_ctx"] == 32768
    assert client.loaded == [65536, 32768]
    client = Client(on_card=())
    assert _fit(tmp_path, 100000, client) == ExtractionProfile("m")


@pytest.mark.parametrize("limit,window", [(40960, 32768), (16384, 16384), (0, 16384)])
def test_the_models_own_limit_is_respected(tmp_path, limit, window):
    assert _fit(tmp_path, 100000, Client(limit=limit)).options["num_ctx"] == window


def test_cancel_stops_trying_windows(tmp_path):
    cancel, client = Event(), Client()
    cancel.set()
    def unexpected_metadata_request(model):
        pytest.fail("A cancelled job should not query Ollama for a reading window.")
    client.get_context_length = unexpected_metadata_request
    assert _fit(tmp_path, 100000, client, cancel) == ExtractionProfile("m") and client.loaded == []
