# simplicitor/app/services/ollama_client.py
# Phase 2: Ollama REST client
import logging
from dataclasses import dataclass, field
import ipaddress
from urllib.parse import urlsplit

import requests

from app.config.defaults import (
    EXTRACTION_NUM_CTX,
    EXTRACTION_NUM_PREDICT,
    CREATE_NUM_CTX,
    OLLAMA_CHAT_ENDPOINT,
    OLLAMA_GENERATE_ENDPOINT,
    OLLAMA_PS_ENDPOINT,
    OLLAMA_SHOW_ENDPOINT,
    OLLAMA_TAGS_ENDPOINT,
    OLLAMA_POLL_TIMEOUT_S,
    OLLAMA_TIMEOUT_S,
    OLLAMA_MANIPULATION_TIMEOUT_S,
)

logger = logging.getLogger(__name__)


class OllamaConnectionError(Exception):
    """Raised when a network-level error prevents reaching the Ollama API."""
    pass


class OllamaTimeoutError(OllamaConnectionError):
    """Raised when an Ollama API call exceeds its timeout."""
    pass


class OllamaGenerationError(Exception):
    """Raised when the Ollama API returns an unexpected or error response during generation."""
    pass


class OllamaOutputLimitError(OllamaGenerationError):
    """A bounded extraction reply ended early; retain its proposal text for review."""

    def __init__(self, response_text: str) -> None:
        super().__init__("The model reached its output limit. Review the incomplete result.")
        self.response_text = response_text


class OllamaContextLimitError(OllamaGenerationError):
    """Actual prompt usage reached the input budget; preserve the reply for flagged review."""

    def __init__(self, response_text: str) -> None:
        super().__init__("The model input reached its context limit. Increase context or reduce the request.")
        self.response_text = response_text


@dataclass
class OllamaStatus:
    """Snapshot of Ollama connectivity state."""
    connected: bool = False
    models: list[str] = field(default_factory=list)
    current_model: str = ""


class OllamaClient:
    """HTTP client for the Ollama local API.

    All network methods raise ``OllamaConnectionError`` on
    ``requests.RequestException``. The ``generate`` method additionally raises
    ``OllamaGenerationError`` when the server returns a non-200 status or the
    response JSON does not contain a ``"response"`` key.

    ``check_connection`` is the sole exception: it never raises and returns a
    plain bool, making it safe to call from a polling loop.
    """

    def __init__(self, base_url: str) -> None:
        """Initialise the client with the Ollama server base URL.

        Args:
            base_url: Root URL of the Ollama server, e.g. ``"http://localhost:11434"``.
        """
        self._base_url = base_url

    # ------------------------------------------------------------------
    # Connectivity
    # ------------------------------------------------------------------

    def check_connection(self) -> bool:
        """Return ``True`` if Ollama is reachable, ``False`` otherwise.

        Performs a GET to ``/api/tags`` with the short ``OLLAMA_POLL_TIMEOUT_S``
        timeout.  Never raises; any exception is caught and results in ``False``.
        """
        try:
            response = requests.get(f"{self._base_url}{OLLAMA_TAGS_ENDPOINT}", timeout=OLLAMA_POLL_TIMEOUT_S)
            return response.status_code == 200
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Model discovery
    # ------------------------------------------------------------------

    def get_models(self, timeout: int = OLLAMA_TIMEOUT_S) -> list[str]:
        """Return the list of installed model names from ``/api/tags``.

        Args:
            timeout: Request timeout in seconds (poll loops pass a short one).

        Returns:
            A list of model name strings (may be empty).

        Raises:
            OllamaConnectionError: If the request fails for any network reason.
        """
        try:
            response = requests.get(f"{self._base_url}{OLLAMA_TAGS_ENDPOINT}", timeout=timeout)
            response.raise_for_status()
            models = response.json()["models"]
            return [m["name"] for m in models]
        except requests.RequestException as exc:
            raise OllamaConnectionError(f"Could not reach Ollama at {self._base_url}: {exc}") from exc

    def get_running_model(self, timeout: int = OLLAMA_TIMEOUT_S) -> str:
        """Return the name of the currently loaded model from ``/api/ps``.

        Args:
            timeout: Request timeout in seconds (poll loops pass a short one).

        Returns:
            The model name string, or ``""`` if no model is currently running.

        Raises:
            OllamaConnectionError: If the request fails for any network reason.
        """
        try:
            response = requests.get(f"{self._base_url}{OLLAMA_PS_ENDPOINT}", timeout=timeout)
            response.raise_for_status()
            models = response.json()["models"]
            return models[0]["name"] if models else ""
        except requests.RequestException as exc:
            raise OllamaConnectionError(f"Could not reach Ollama at {self._base_url}: {exc}") from exc

    def get_model_info(self, name: str, timeout: int = OLLAMA_TIMEOUT_S) -> dict:
        """Return the raw info dict for a model via ``POST /api/show``.

        Args:
            name: The model name to query (e.g. ``"llama3"``).
            timeout: Request timeout in seconds (poll loops pass a short one).

        Returns:
            The response JSON as a ``dict``.

        Raises:
            OllamaConnectionError: If the request fails for any network reason.
        """
        try:
            response = requests.post(f"{self._base_url}{OLLAMA_SHOW_ENDPOINT}", json={"name": name}, timeout=timeout)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            raise OllamaConnectionError(f"Could not reach Ollama at {self._base_url}: {exc}") from exc

    def get_model_params(self, model_name: str, timeout: int = OLLAMA_TIMEOUT_S) -> int:
        """Return the parameter count for a model.

        Tries ``info["modelinfo"]["general.parameter_count"]`` first, then falls
        back to parsing ``info["details"]["parameter_size"]`` (e.g. ``"7.2B"``).

        Args:
            model_name: The model to query.
            timeout: Request timeout in seconds (poll loops pass a short one).

        Returns:
            Integer parameter count, or ``0`` if it cannot be determined.
            Never raises.
        """
        try:
            info = self.get_model_info(model_name, timeout=timeout)
        except OllamaConnectionError:
            return 0

        try:
            return int(info["modelinfo"]["general.parameter_count"])
        except (KeyError, TypeError, ValueError):
            pass

        # Fallback: parse a human-readable size string like "7.2B" or "350M"
        try:
            size_str: str = info["details"]["parameter_size"]
            multipliers = {"B": 1_000_000_000, "M": 1_000_000, "K": 1_000}
            for suffix, multiplier in multipliers.items():
                if size_str.upper().endswith(suffix):
                    numeric_part = size_str[:-1]  # strip trailing letter
                    return int(float(numeric_part) * multiplier)
        except (KeyError, TypeError, ValueError, AttributeError):
            pass

        return 0

    def get_context_length(self, model_name: str, timeout: int = OLLAMA_TIMEOUT_S) -> int:
        """Return the longest window the model supports, or 0 when unknown. Never raises."""
        try:
            info = self.get_model_info(model_name, timeout=timeout)["model_info"]
            return int(info[f"{info['general.architecture']}.context_length"])
        except (OllamaConnectionError, KeyError, TypeError, ValueError):
            return 0

    def is_on_card(self, model_name: str, timeout: int = OLLAMA_TIMEOUT_S) -> bool | None:
        """Whether the loaded model is entirely in graphics memory; None when not loaded."""
        try:
            response = requests.get(f"{self._base_url}{OLLAMA_PS_ENDPOINT}", timeout=timeout)
            response.raise_for_status()
            for entry in response.json()["models"]:
                if entry["name"] in (model_name, f"{model_name}:latest"):
                    return int(entry["size_vram"]) >= int(entry["size"]) > 0
        except (requests.RequestException, KeyError, TypeError, ValueError):
            pass
        return None

    def load_on_card(self, model_name: str, num_ctx: int, timeout: int | None = None) -> bool:
        """Load the model with this window and report whether it fits on the card. Never raises.

        A request without a prompt loads the model and generates nothing.
        """
        try:
            response = requests.post(
                f"{self._base_url}{OLLAMA_GENERATE_ENDPOINT}",
                json={"model": model_name, "stream": False, "options": {"num_ctx": num_ctx}},
                timeout=timeout if timeout is not None else OLLAMA_MANIPULATION_TIMEOUT_S,
            )
            if response.status_code != 200:
                return False
        except requests.RequestException:
            return False
        return self.is_on_card(model_name) is True

    # ------------------------------------------------------------------
    # Generation
    # ------------------------------------------------------------------

    def generate(
        self,
        model: str,
        prompt: str,
        system: str,
        output_format: dict | str | None = None,
        timeout: int | None = None,
        *,
        options: dict | None = None,
        think: bool | None = None,
        local_only: bool = False,
    ) -> str:
        """Send a generation request to ``/api/generate`` and return the response text.

        Args:
            model: The Ollama model name to use.
            prompt: The user prompt text.
            system: The system message text.
            output_format: Optional value passed as Ollama's ``format`` parameter.
                Use ``"json"`` to request JSON output (universally supported), or a
                JSON Schema dict for structured output (newer Ollama / model support required).
            timeout: Request timeout in seconds. Defaults to ``OLLAMA_TIMEOUT_S``.
            options: Optional Ollama generation settings, copied into the request.
            think: Optional thinking policy; omitted for existing callers.
            local_only: Require loopback and disable environment proxies for extraction.

        Returns:
            The ``"response"`` field from the Ollama API JSON reply.

        Raises:
            OllamaTimeoutError: If the request exceeds the timeout.
            OllamaConnectionError: If the HTTP request fails for any other network reason.
            OllamaGenerationError: If the server returns a non-200 status code or
                the response body does not contain a ``"response"`` key.
        """
        body: dict = {
            "model": model,
            "prompt": prompt,
            "system": system,
            "stream": False,
        }
        if output_format is not None:
            body["format"] = output_format
        if options is not None:
            body["options"] = dict(options)
        if think is not None:
            body["think"] = think

        effective_timeout = timeout if timeout is not None else OLLAMA_TIMEOUT_S

        if local_only:
            return self._generate_local(body, effective_timeout)

        try:
            response = requests.post(
                f"{self._base_url}{OLLAMA_GENERATE_ENDPOINT}",
                json=body,
                timeout=effective_timeout,
            )
        except requests.Timeout as exc:
            raise OllamaTimeoutError(str(exc)) from exc
        except requests.RequestException as exc:
            raise OllamaConnectionError(str(exc)) from exc

        if response.status_code != 200:
            raise OllamaGenerationError(
                f"Ollama returned status {response.status_code}: {response.text}"
            )

        data = response.json()
        if "response" not in data:
            raise OllamaGenerationError(
                f"Ollama response missing 'response' key. Got: {list(data.keys())}"
            )

        return data["response"]

    def _generate_local(self, body: dict, timeout: int) -> str:
        try:
            parsed = urlsplit(self._base_url)
            local = (parsed.hostname == "localhost"
                     or ipaddress.ip_address(parsed.hostname).is_loopback)
            if (parsed.scheme not in ("http", "https") or parsed.username
                    or parsed.password or not local):
                raise ValueError
        except ValueError:
            raise OllamaGenerationError("Extraction requires a local loopback Ollama URL.") from None
        try:
            with requests.Session() as session:
                session.trust_env = False
                response = session.post(
                    self._base_url.rstrip("/") + OLLAMA_GENERATE_ENDPOINT,
                    json=body, timeout=timeout,
                )
                if response.status_code != 200:
                    raise OllamaGenerationError("The local model request failed. Check Ollama.")
                data = response.json()
        except requests.Timeout:
            raise OllamaTimeoutError("The local model timed out. Retry or use fewer columns.") from None
        except requests.RequestException:
            raise OllamaConnectionError("Could not reach local Ollama. Check that it is running.") from None
        except ValueError:
            raise OllamaGenerationError("The local model returned invalid JSON. Retry the request.") from None
        if not isinstance(data, dict) or not isinstance(data.get("response"), str):
            raise OllamaGenerationError("The local model returned an invalid response. Retry.")
        prompt_count = data.get("prompt_eval_count")
        if type(prompt_count) is not int or prompt_count < 0:
            raise OllamaGenerationError("The local model did not report valid prompt token usage. Retry.")
        options = body.get("options", {})
        context = options.get("num_ctx", EXTRACTION_NUM_CTX)
        output = options.get("num_predict", EXTRACTION_NUM_PREDICT)
        if prompt_count >= context - output:
            raise OllamaContextLimitError(data["response"])
        if data.get("done_reason") == "length" or data.get("done") is False:
            raise OllamaOutputLimitError(data["response"])
        return data["response"]

    def chat_completion(
        self,
        messages: list[dict],
        model: str,
        temperature: float = 0.3,
        timeout: int | None = None,
        max_tokens: int | None = None,
        json_mode: bool = True,
    ) -> str:
        """Send a chat request to ``/api/chat`` with thinking off and return the content string.

        The native endpoint accepts ``num_ctx``; the OpenAI-compatible one does not, and
        Ollama's own default window is too small for a slide deck on cards under 24 GB.

        Args:
            messages: List of message dicts with "role" and "content" keys.
            model: The Ollama model name to use.
            temperature: Sampling temperature (default 0.3 for structured output).
            timeout: Request timeout in seconds. Defaults to ``OLLAMA_TIMEOUT_S``.
            max_tokens: Maximum tokens to generate. None means Ollama's default applies.
                Pass an explicit value to raise the output budget on repair attempts.
            json_mode: When True (default), include ``format="json"`` in the request body so
                Ollama applies grammar-constrained decoding. Pass False to opt out: the caller
                is responsible for getting JSON via prompt instructions in that case. The
                templated path opts out because grammar-constrained mode on gemma4-class
                models degenerates into dead-end token streams.

        Returns:
            The ``message.content`` string from the response.

        Raises:
            OllamaTimeoutError: If the request exceeds the timeout.
            OllamaConnectionError: If the HTTP request fails for any other network reason.
            OllamaGenerationError: If the server returns a non-200 status or the response
                does not contain ``message.content``.
        """
        options: dict = {"num_ctx": CREATE_NUM_CTX, "temperature": temperature}
        if max_tokens is not None:
            options["num_predict"] = max_tokens
        body: dict = {"model": model, "messages": messages, "stream": False, "think": False,
                      "options": options}
        if json_mode:
            body["format"] = "json"
        effective_timeout = timeout if timeout is not None else OLLAMA_TIMEOUT_S

        try:
            response = requests.post(
                f"{self._base_url}{OLLAMA_CHAT_ENDPOINT}",
                json=body,
                timeout=effective_timeout,
            )
        except requests.Timeout as exc:
            raise OllamaTimeoutError(str(exc)) from exc
        except requests.RequestException as exc:
            raise OllamaConnectionError(str(exc)) from exc

        if response.status_code != 200:
            raise OllamaGenerationError(
                f"Ollama returned status {response.status_code}: {response.text}"
            )

        try:
            data = response.json()
            content = data["message"]["content"]
            finish_reason = data.get("done_reason", "unknown")
        except (KeyError, TypeError, ValueError) as exc:
            raise OllamaGenerationError(
                f"Unexpected response format from Ollama chat: {exc}"
            ) from exc

        if finish_reason != "stop":
            logger.warning("chat_completion done_reason=%s (model=%s)", finish_reason, model)
        return content
