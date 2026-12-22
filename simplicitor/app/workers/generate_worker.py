# simplicitor/app/workers/generate_worker.py
# Phase 3: File generation worker
import logging
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject, QThread, Signal

from app.services.file_generator import FileGenerator, FileGenerationError
from app.config.defaults import CREATE_NUM_CTX, CREATE_TIMEOUT_S, CREATE_TOO_LONG_MESSAGE
from app.services.ollama_client import (
    OllamaClient, OllamaConnectionError, OllamaGenerationError, OllamaTimeoutError,
)

logger = logging.getLogger(__name__)

# Prompts directory: two levels up from this file (app/workers → app → simplicitor), then prompts/
PROMPTS_DIR = Path(__file__).parent.parent.parent / "prompts"

_PROMPT_FILES: dict[str, str] = {
    "PDF (.pdf)": "system_word.txt",
    "Word (.docx)": "system_word.txt",
    "Excel (.xlsx)": "system_excel.txt",
    "PowerPoint (.pptx)": "system_pptx.txt",
}


class GenerateWorker(QObject):
    """Runs LLM generation and file writing on a background QThread (Phase 3).

    Signals:
        started: emitted when run() begins.
        progress: emitted with a status message string at key steps.
        completed: emitted with output file path on success.
        failed: emitted with user-friendly error message on failure.
    """

    started = Signal()
    progress = Signal(str)    # status message
    completed = Signal(str)   # output_file_path
    failed = Signal(str)      # user_friendly_error_message

    def __init__(
        self,
        file_type: str,
        save_path: str,
        prompt: str,
        model: str,
        client: OllamaClient,
    ) -> None:
        """Initialise the worker.

        Args:
            file_type: One of the GENERATE_FILE_TYPES values.
            save_path: Full path (including filename) for the output file.
            prompt: The user's natural-language prompt.
            model: Ollama model name to use for generation.
            client: An OllamaClient instance for making API calls.
        """
        super().__init__()
        self.file_type = file_type
        self.save_path = save_path
        self.prompt = prompt
        self.model = model
        self._client = client

    def _ask(self, prompt: str, system_prompt: str) -> str:
        """One request with thinking off and a window large enough for a long document."""
        return self._client.generate(self.model, prompt, system_prompt, timeout=CREATE_TIMEOUT_S,
                                     options={"num_ctx": CREATE_NUM_CTX}, think=False)

    def run(self) -> None:
        """Execute the generation pipeline. Called by QThread via started signal.

        Emits started(), then progress() messages throughout, and finally either
        completed(path) or failed(message).
        """
        terminal = None
        try:
            self.started.emit()
            self.progress.emit("Sending prompt to AI\u2026")

            # Load system prompt
            prompt_filename = _PROMPT_FILES.get(self.file_type)
            if prompt_filename is None:
                logger.error("No system prompt mapping for file type %r", self.file_type)
                terminal = (
                    self.failed,
                    (
                        f"System configuration error: unknown file type {self.file_type!r}",
                    ),
                )
                return

            prompt_path = PROMPTS_DIR / prompt_filename
            try:
                system_prompt = prompt_path.read_text(encoding="utf-8")
            except OSError as exc:
                logger.error("Could not read system prompt file: %s", type(exc).__name__)
                terminal = (
                    self.failed,
                    (
                        f"System configuration error: missing prompt file {prompt_filename}",
                    ),
                )
                return

            # No format constraint: the system prompt asks for JSON only and .clean() extracts it.
            start = time.monotonic()
            try:
                llm_response = self._ask(self.prompt, system_prompt)
            except OllamaTimeoutError:  # subclass of OllamaConnectionError: catch first
                logger.error("Ollama timed out during generation")
                terminal = (self.failed, (CREATE_TOO_LONG_MESSAGE,))
                return
            except OllamaConnectionError as exc:
                logger.error("Ollama connection lost during generation: %s", type(exc).__name__)
                terminal = (
                    self.failed,
                    (
                        "The AI engine stopped responding. Please check Ollama is running.",
                    ),
                )
                return
            except OllamaGenerationError as exc:
                logger.error("Ollama generation error: %s", type(exc).__name__)
                terminal = (
                    self.failed,
                    (
                        "The AI returned an unexpected response. Please try again.",
                    ),
                )
                return

            # Metadata only: model, duration, and length. Never the response text.
            logger.info(
                "LLM generation complete: model=%s duration=%.1fs response_chars=%d",
                self.model, time.monotonic() - start, len(llm_response),
            )

            self.progress.emit("Generating file\u2026")

            output_path = Path(self.save_path)

            try:
                result_path = FileGenerator().generate(self.file_type, llm_response, output_path)
            except FileGenerationError as exc:
                # Retry once with a simplified prompt
                logger.warning(
                    "First generation attempt failed (%s), retrying with simplified prompt",
                    type(exc).__name__
                )
                self.progress.emit("Retrying with simplified prompt\u2026")
                simplified = f"Generate a simple {self.file_type} document about: {self.prompt[:200]}"
                retry_start = time.monotonic()
                try:
                    llm_response2 = self._ask(simplified, system_prompt)
                    logger.info(
                        "LLM retry generation complete: model=%s duration=%.1fs response_chars=%d",
                        self.model, time.monotonic() - retry_start, len(llm_response2),
                    )
                    result_path = FileGenerator().generate(self.file_type, llm_response2, output_path)
                except OllamaTimeoutError:
                    logger.error("Retry timed out")
                    terminal = (self.failed, (CREATE_TOO_LONG_MESSAGE,))
                    return
                except (OllamaConnectionError, OllamaGenerationError) as retry_exc:
                    logger.error("Retry Ollama call failed: %s", type(retry_exc).__name__)
                    terminal = (
                        self.failed,
                        (
                            "The AI engine stopped responding. Please check Ollama is running.",
                        ),
                    )
                    return
                except FileGenerationError as retry_exc:
                    logger.error("Retry also produced unparseable response: %s", type(retry_exc).__name__)
                    terminal = (
                        self.failed,
                        (
                            "Could not generate file. Please try a simpler or shorter prompt.",
                        ),
                    )
                    return
                except OSError as retry_exc:
                    logger.error("Retry file write failed: %s", type(retry_exc).__name__)
                    terminal = (
                        self.failed,
                        (
                            f"Could not save file to {self.save_path}. "
                            "Check the folder exists and you have write permission.",
                        ),
                    )
                    return
                except Exception as retry_exc:
                    logger.error("Retry unexpected error: %s", type(retry_exc).__name__)
                    terminal = (
                        self.failed,
                        (
                            "Could not generate file. Please try a simpler or shorter prompt.",
                        ),
                    )
                    return
                terminal = (self.completed, (str(result_path),))
                return
            except OSError as exc:
                logger.error("File write failed: %s", type(exc).__name__)
                terminal = (
                    self.failed,
                    (
                        f"Could not save file to {self.save_path}. "
                        "Check the folder exists and you have write permission.",
                    ),
                )
                return
            except Exception as exc:
                logger.error("Unexpected error during file generation: %s", type(exc).__name__)
                terminal = (
                    self.failed,
                    (
                        "Could not generate file. Please try a simpler or shorter prompt.",
                    ),
                )
                return

            terminal = (self.completed, (str(result_path),))
        finally:
            # Avoid concurrent worker destruction and GUI-side Qt/GIL locking.
            current_thread = QThread.currentThread()
            gui_thread = QCoreApplication.instance().thread()
            if self.thread() == current_thread and current_thread != gui_thread:
                self.moveToThread(gui_thread)
            if terminal is not None:
                signal, args = terminal
                signal.emit(*args)
