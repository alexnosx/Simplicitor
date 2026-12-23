"""Choose how much the model reads at once; no Qt and no hardware inspection."""
from dataclasses import replace
from threading import Event

from app.config.defaults import EXTRACTION_LARGE_WINDOW_TIMEOUT_S, EXTRACTION_LARGER_WINDOWS
from app.services.ollama_client import OllamaClient
from extraction.models import ColumnSpec, ExtractionProfile, SourceDocument
from extraction.sectioning import ContextBudgetError, make_sections


def _with_window(profile: ExtractionProfile, window: int) -> ExtractionProfile:
    return replace(profile, options={**profile.options, "num_ctx": window},
                   timeout=max(profile.timeout, EXTRACTION_LARGE_WINDOW_TIMEOUT_S))


def _reads_whole(documents: tuple[SourceDocument, ...], columns: tuple[ColumnSpec, ...],
                 request: str, profile: ExtractionProfile) -> bool:
    try:
        sections = make_sections(documents, profile, columns=columns, request=request)
    except ContextBudgetError:
        return False
    return len(sections) == len(documents) and not any(s.excluded for s in sections)


def fit_window(
    documents: tuple[SourceDocument, ...], columns: tuple[ColumnSpec, ...], request: str,
    profile: ExtractionProfile, client: OllamaClient, cancel: Event,
) -> ExtractionProfile:
    """Return a profile that keeps long files whole when the graphics card allows it.

    Files that fit the standard window need no request to Ollama. For longer files, try the
    smallest larger window that holds them all, then smaller ones, and use the first one
    Ollama loads completely on the card. Otherwise keep the standard window and sections.
    """
    if _reads_whole(documents, columns, request, profile):
        return profile
    if cancel.is_set():
        return profile
    standard = profile.options["num_ctx"]
    limit = client.get_context_length(profile.model)
    larger = [w for w in EXTRACTION_LARGER_WINDOWS if standard < w <= limit]
    wanted = next((i for i, window in enumerate(larger)
                   if _reads_whole(documents, columns, request, _with_window(profile, window))),
                  len(larger) - 1)
    for window in reversed(larger[:wanted + 1]):
        if cancel.is_set():
            break
        if client.load_on_card(profile.model, window):
            return _with_window(profile, window)
    return profile
