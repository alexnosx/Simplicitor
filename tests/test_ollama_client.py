# tests/test_ollama_client.py
# TDD tests for the Phase 2 OllamaClient REST implementation.
import pytest
from unittest.mock import MagicMock, patch

import requests

from app.config.defaults import OLLAMA_POLL_TIMEOUT_S
from app.services.ollama_client import (
    OllamaClient,
    OllamaConnectionError,
    OllamaGenerationError,
    OllamaStatus,
    OllamaTimeoutError,
)

BASE_URL = "http://localhost:11434"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mock_response(status_code: int = 200, json_data: dict | None = None) -> MagicMock:
    """Return a minimal mock that looks like a requests.Response."""
    mock = MagicMock()
    mock.status_code = status_code
    mock.json.return_value = json_data or {}
    if status_code >= 400:
        mock.raise_for_status.side_effect = requests.HTTPError(response=mock)
    else:
        mock.raise_for_status.return_value = None
    return mock


# ---------------------------------------------------------------------------
# OllamaStatus dataclass (sanity check — must not be removed)
# ---------------------------------------------------------------------------

class TestOllamaStatus:
    def test_defaults(self) -> None:
        s = OllamaStatus()
        assert s.connected is False
        assert s.models == []
        assert s.current_model == ""

    def test_custom_values(self) -> None:
        s = OllamaStatus(connected=True, models=["llama3"], current_model="llama3")
        assert s.connected is True
        assert s.models == ["llama3"]
        assert s.current_model == "llama3"


# ---------------------------------------------------------------------------
# Custom exceptions
# ---------------------------------------------------------------------------

class TestCustomExceptions:
    def test_ollama_connection_error_is_exception(self) -> None:
        exc = OllamaConnectionError("oops")
        assert isinstance(exc, Exception)

    def test_ollama_generation_error_is_exception(self) -> None:
        exc = OllamaGenerationError("bad response")
        assert isinstance(exc, Exception)

    def test_exceptions_are_distinct(self) -> None:
        assert OllamaConnectionError is not OllamaGenerationError


# ---------------------------------------------------------------------------
# OllamaClient.__init__
# ---------------------------------------------------------------------------

class TestOllamaClientInit:
    def test_stores_base_url(self) -> None:
        client = OllamaClient(BASE_URL)
        assert client._base_url == BASE_URL


# ---------------------------------------------------------------------------
# check_connection
# ---------------------------------------------------------------------------

class TestCheckConnection:
    @patch("app.services.ollama_client.requests.get")
    def test_returns_true_on_200(self, mock_get: MagicMock) -> None:
        mock_get.return_value = _mock_response(200)
        client = OllamaClient(BASE_URL)
        assert client.check_connection() is True

    @patch("app.services.ollama_client.requests.get")
    def test_returns_false_on_non_200(self, mock_get: MagicMock) -> None:
        mock_get.return_value = _mock_response(500)
        client = OllamaClient(BASE_URL)
        assert client.check_connection() is False

    @patch("app.services.ollama_client.requests.get", side_effect=requests.ConnectionError)
    def test_returns_false_on_connection_error(self, _mock_get: MagicMock) -> None:
        client = OllamaClient(BASE_URL)
        assert client.check_connection() is False

    @patch("app.services.ollama_client.requests.get", side_effect=requests.Timeout)
    def test_returns_false_on_timeout(self, _mock_get: MagicMock) -> None:
        client = OllamaClient(BASE_URL)
        assert client.check_connection() is False

    @patch("app.services.ollama_client.requests.get")
    def test_hits_correct_endpoint(self, mock_get: MagicMock) -> None:
        mock_get.return_value = _mock_response(200)
        OllamaClient(BASE_URL).check_connection()
        mock_get.assert_called_once_with(f"{BASE_URL}/api/tags", timeout=OLLAMA_POLL_TIMEOUT_S)

    @patch("app.services.ollama_client.requests.get", side_effect=requests.RequestException)
    def test_does_not_raise(self, _mock_get: MagicMock) -> None:
        # Must never raise — only return bool
        client = OllamaClient(BASE_URL)
        result = client.check_connection()
        assert result is False


# ---------------------------------------------------------------------------
# get_models
# ---------------------------------------------------------------------------

class TestGetModels:
    @patch("app.services.ollama_client.requests.get")
    def test_returns_model_names(self, mock_get: MagicMock) -> None:
        mock_get.return_value = _mock_response(
            200,
            {"models": [{"name": "llama3"}, {"name": "mistral"}]},
        )
        client = OllamaClient(BASE_URL)
        assert client.get_models() == ["llama3", "mistral"]

    @patch("app.services.ollama_client.requests.get")
    def test_returns_empty_list_when_no_models(self, mock_get: MagicMock) -> None:
        mock_get.return_value = _mock_response(200, {"models": []})
        client = OllamaClient(BASE_URL)
        assert client.get_models() == []

    @patch("app.services.ollama_client.requests.get")
    def test_hits_correct_endpoint(self, mock_get: MagicMock) -> None:
        mock_get.return_value = _mock_response(200, {"models": []})
        OllamaClient(BASE_URL).get_models()
        mock_get.assert_called_once()
        call_url = mock_get.call_args[0][0]
        assert call_url == f"{BASE_URL}/api/tags"

    @patch("app.services.ollama_client.requests.get", side_effect=requests.ConnectionError)
    def test_raises_connection_error_on_network_failure(self, _mock_get: MagicMock) -> None:
        client = OllamaClient(BASE_URL)
        with pytest.raises(OllamaConnectionError):
            client.get_models()

    @patch("app.services.ollama_client.requests.get", side_effect=requests.Timeout)
    def test_raises_connection_error_on_timeout(self, _mock_get: MagicMock) -> None:
        client = OllamaClient(BASE_URL)
        with pytest.raises(OllamaConnectionError):
            client.get_models()


# ---------------------------------------------------------------------------
# get_running_model
# ---------------------------------------------------------------------------

class TestGetRunningModel:
    @patch("app.services.ollama_client.requests.get")
    def test_returns_first_model_name(self, mock_get: MagicMock) -> None:
        mock_get.return_value = _mock_response(
            200,
            {"models": [{"name": "llama3"}, {"name": "mistral"}]},
        )
        client = OllamaClient(BASE_URL)
        assert client.get_running_model() == "llama3"

    @patch("app.services.ollama_client.requests.get")
    def test_returns_empty_string_when_no_model_running(self, mock_get: MagicMock) -> None:
        mock_get.return_value = _mock_response(200, {"models": []})
        client = OllamaClient(BASE_URL)
        assert client.get_running_model() == ""

    @patch("app.services.ollama_client.requests.get")
    def test_hits_ps_endpoint(self, mock_get: MagicMock) -> None:
        mock_get.return_value = _mock_response(200, {"models": []})
        OllamaClient(BASE_URL).get_running_model()
        call_url = mock_get.call_args[0][0]
        assert call_url == f"{BASE_URL}/api/ps"

    @patch("app.services.ollama_client.requests.get", side_effect=requests.ConnectionError)
    def test_raises_connection_error_on_network_failure(self, _mock_get: MagicMock) -> None:
        client = OllamaClient(BASE_URL)
        with pytest.raises(OllamaConnectionError):
            client.get_running_model()

    @patch("app.services.ollama_client.requests.get")
    def test_get_running_model_raises_on_timeout(self, mock_get: MagicMock) -> None:
        mock_get.side_effect = requests.Timeout()
        client = OllamaClient(BASE_URL)
        with pytest.raises(OllamaConnectionError):
            client.get_running_model()


# ---------------------------------------------------------------------------
# get_model_info
# ---------------------------------------------------------------------------

class TestGetModelInfo:
    @patch("app.services.ollama_client.requests.post")
    def test_returns_response_json(self, mock_post: MagicMock) -> None:
        payload = {"modelinfo": {"general.parameter_count": 7_000_000_000}, "details": {}}
        mock_post.return_value = _mock_response(200, payload)
        client = OllamaClient(BASE_URL)
        result = client.get_model_info("llama3")
        assert result == payload

    @patch("app.services.ollama_client.requests.post")
    def test_posts_to_correct_endpoint(self, mock_post: MagicMock) -> None:
        mock_post.return_value = _mock_response(200, {})
        OllamaClient(BASE_URL).get_model_info("llama3")
        call_url = mock_post.call_args[0][0]
        assert call_url == f"{BASE_URL}/api/show"

    @patch("app.services.ollama_client.requests.post")
    def test_sends_name_in_body(self, mock_post: MagicMock) -> None:
        mock_post.return_value = _mock_response(200, {})
        OllamaClient(BASE_URL).get_model_info("llama3")
        kwargs = mock_post.call_args[1]
        assert kwargs.get("json") == {"name": "llama3"}

    @patch("app.services.ollama_client.requests.post", side_effect=requests.ConnectionError)
    def test_raises_connection_error(self, _mock_post: MagicMock) -> None:
        client = OllamaClient(BASE_URL)
        with pytest.raises(OllamaConnectionError):
            client.get_model_info("llama3")


# ---------------------------------------------------------------------------
# get_model_params
# ---------------------------------------------------------------------------

class TestGetModelParams:
    @patch("app.services.ollama_client.requests.post")
    def test_uses_modelinfo_key_when_present(self, mock_post: MagicMock) -> None:
        payload = {"modelinfo": {"general.parameter_count": 8_000_000_000}, "details": {}}
        mock_post.return_value = _mock_response(200, payload)
        client = OllamaClient(BASE_URL)
        assert client.get_model_params("llama3") == 8_000_000_000

    @patch("app.services.ollama_client.requests.post")
    def test_falls_back_to_details_billion(self, mock_post: MagicMock) -> None:
        payload = {"modelinfo": {}, "details": {"parameter_size": "7.2B"}}
        mock_post.return_value = _mock_response(200, payload)
        client = OllamaClient(BASE_URL)
        assert client.get_model_params("llama3") == 7_200_000_000

    @patch("app.services.ollama_client.requests.post")
    def test_falls_back_to_details_million(self, mock_post: MagicMock) -> None:
        payload = {"modelinfo": {}, "details": {"parameter_size": "350M"}}
        mock_post.return_value = _mock_response(200, payload)
        client = OllamaClient(BASE_URL)
        assert client.get_model_params("llama3") == 350_000_000

    @patch("app.services.ollama_client.requests.post")
    def test_falls_back_to_details_kilo(self, mock_post: MagicMock) -> None:
        payload = {"modelinfo": {}, "details": {"parameter_size": "500K"}}
        mock_post.return_value = _mock_response(200, payload)
        client = OllamaClient(BASE_URL)
        assert client.get_model_params("llama3") == 500_000

    @patch("app.services.ollama_client.requests.post")
    def test_returns_zero_when_keys_missing(self, mock_post: MagicMock) -> None:
        mock_post.return_value = _mock_response(200, {})
        client = OllamaClient(BASE_URL)
        assert client.get_model_params("llama3") == 0

    @patch("app.services.ollama_client.requests.post")
    def test_returns_zero_on_unparseable_size(self, mock_post: MagicMock) -> None:
        payload = {"modelinfo": {}, "details": {"parameter_size": "unknown"}}
        mock_post.return_value = _mock_response(200, payload)
        client = OllamaClient(BASE_URL)
        assert client.get_model_params("llama3") == 0

    @patch("app.services.ollama_client.requests.post", side_effect=requests.ConnectionError)
    def test_returns_zero_on_network_failure(self, _mock_post: MagicMock) -> None:
        # get_model_params should never raise; swallows OllamaConnectionError too
        client = OllamaClient(BASE_URL)
        assert client.get_model_params("llama3") == 0

    @patch("app.services.ollama_client.requests.post")
    def test_prefers_modelinfo_over_details(self, mock_post: MagicMock) -> None:
        """modelinfo key takes precedence over details fallback."""
        payload = {
            "modelinfo": {"general.parameter_count": 13_000_000_000},
            "details": {"parameter_size": "7B"},
        }
        mock_post.return_value = _mock_response(200, payload)
        client = OllamaClient(BASE_URL)
        assert client.get_model_params("llama3") == 13_000_000_000


# ---------------------------------------------------------------------------
# generate
# ---------------------------------------------------------------------------

class TestGenerate:
    @patch("app.services.ollama_client.requests.post")
    def test_returns_response_text(self, mock_post: MagicMock) -> None:
        mock_post.return_value = _mock_response(200, {"response": "Hello, world!"})
        client = OllamaClient(BASE_URL)
        result = client.generate("llama3", "Say hi", "You are helpful")
        assert result == "Hello, world!"

    @patch("app.services.ollama_client.requests.post")
    def test_posts_to_correct_endpoint(self, mock_post: MagicMock) -> None:
        mock_post.return_value = _mock_response(200, {"response": "ok"})
        OllamaClient(BASE_URL).generate("llama3", "prompt", "system")
        call_url = mock_post.call_args[0][0]
        assert call_url == f"{BASE_URL}/api/generate"

    @patch("app.services.ollama_client.requests.post")
    def test_sends_correct_body_without_format(self, mock_post: MagicMock) -> None:
        mock_post.return_value = _mock_response(200, {"response": "ok"})
        OllamaClient(BASE_URL).generate("llama3", "the prompt", "the system")
        body = mock_post.call_args[1]["json"]
        assert body["model"] == "llama3"
        assert body["prompt"] == "the prompt"
        assert body["system"] == "the system"
        assert body["stream"] is False
        assert "format" not in body

    @patch("app.services.ollama_client.requests.post")
    def test_sends_format_when_provided(self, mock_post: MagicMock) -> None:
        mock_post.return_value = _mock_response(200, {"response": "ok"})
        fmt = {"type": "object", "properties": {}}
        OllamaClient(BASE_URL).generate("llama3", "p", "s", output_format=fmt)
        body = mock_post.call_args[1]["json"]
        assert body["format"] == fmt

    @patch("app.services.ollama_client.requests.post", side_effect=requests.ConnectionError)
    def test_raises_connection_error_on_network_failure(self, _mock_post: MagicMock) -> None:
        client = OllamaClient(BASE_URL)
        with pytest.raises(OllamaConnectionError):
            client.generate("llama3", "p", "s")

    @patch("app.services.ollama_client.requests.post")
    def test_raises_generation_error_on_non_200(self, mock_post: MagicMock) -> None:
        mock_post.return_value = _mock_response(500, {"error": "model error"})
        client = OllamaClient(BASE_URL)
        with pytest.raises(OllamaGenerationError):
            client.generate("llama3", "p", "s")

    @patch("app.services.ollama_client.requests.post")
    def test_raises_generation_error_when_response_key_missing(self, mock_post: MagicMock) -> None:
        mock_post.return_value = _mock_response(200, {"no_response_key": True})
        client = OllamaClient(BASE_URL)
        with pytest.raises(OllamaGenerationError):
            client.generate("llama3", "p", "s")

    @patch("app.services.ollama_client.requests.post", side_effect=requests.Timeout)
    def test_raises_connection_error_on_timeout(self, _mock_post: MagicMock) -> None:
        client = OllamaClient(BASE_URL)
        with pytest.raises(OllamaConnectionError):
            client.generate("llama3", "p", "s")

    def test_local_extraction_uses_schema_options_and_proxy_free_session(self):
        session = MagicMock()
        session.__enter__.return_value = session
        session.post.return_value = _mock_response(200, {
            "response": "result", "done_reason": "stop", "prompt_eval_count": 100,
        })
        schema = {"type": "object"}
        options = {"num_ctx": 16384, "num_predict": 4096}
        with patch("app.services.ollama_client.requests.Session", return_value=session):
            result = OllamaClient(BASE_URL).generate(
                "qwen3:8b", "prompt", "system", schema, 180,
                options=options, think=False, local_only=True,
            )
        assert result == "result"
        assert session.trust_env is False
        assert session.post.call_args.kwargs == {
            "json": {"model": "qwen3:8b", "prompt": "prompt", "system": "system",
                     "stream": False, "format": schema, "options": options, "think": False},
            "timeout": 180,
        }

    @pytest.mark.parametrize("url", ["https://remote.example", "http://user:pass@localhost:11434"])
    def test_local_extraction_rejects_non_loopback_before_http(self, url):
        with patch("app.services.ollama_client.requests.Session") as session:
            with pytest.raises(OllamaGenerationError, match="local"):
                OllamaClient(url).generate("qwen", "p", "s", local_only=True)
        session.assert_not_called()

    def test_local_output_limit_retains_partial_response_with_safe_error(self):
        from app.services.ollama_client import OllamaOutputLimitError
        session = MagicMock()
        session.__enter__.return_value = session
        session.post.return_value = _mock_response(200, {
            "response": '{"records":', "done_reason": "length", "prompt_eval_count": 100,
        })
        with patch("app.services.ollama_client.requests.Session", return_value=session):
            with pytest.raises(OllamaOutputLimitError) as failure:
                OllamaClient(BASE_URL).generate("qwen", "p", "s", local_only=True)
        assert failure.value.response_text == '{"records":'
        assert "records" not in str(failure.value)

    @pytest.mark.parametrize("payload", [[], {"response": 42}, {"error": "backend details"}])
    def test_local_invalid_response_fails_actionably(self, payload):
        session = MagicMock()
        session.__enter__.return_value = session
        session.post.return_value = _mock_response(200, payload)
        with patch("app.services.ollama_client.requests.Session", return_value=session):
            with pytest.raises(OllamaGenerationError):
                OllamaClient(BASE_URL).generate("qwen", "p", "s", local_only=True)

    @pytest.mark.parametrize("count,truncated", [(289, False), (290, True), (291, True)])
    def test_local_request_checks_actual_prompt_count_at_reserved_output_boundary(self, count, truncated):
        from app.services.ollama_client import OllamaContextLimitError
        session = MagicMock()
        session.__enter__.return_value = session
        session.post.return_value = _mock_response(200, {
            "response": "retained reply", "done_reason": "stop", "prompt_eval_count": count,
        })
        with patch("app.services.ollama_client.requests.Session", return_value=session):
            if truncated:
                with pytest.raises(OllamaContextLimitError) as failure:
                    OllamaClient(BASE_URL).generate("qwen", "p", "s", local_only=True,
                                                   options={"num_ctx": 300, "num_predict": 10})
                assert failure.value.response_text == "retained reply"
            else:
                assert OllamaClient(BASE_URL).generate(
                    "qwen", "p", "s", local_only=True,
                    options={"num_ctx": 300, "num_predict": 10}) == "retained reply"

    @pytest.mark.parametrize("count", [None, -1, True])
    def test_local_request_cannot_treat_invalid_prompt_usage_as_zero(self, count):
        session = MagicMock()
        session.__enter__.return_value = session
        session.post.return_value = _mock_response(200, {
            "response": "reply", "done_reason": "stop", "prompt_eval_count": count,
        })
        with patch("app.services.ollama_client.requests.Session", return_value=session):
            with pytest.raises(OllamaGenerationError, match="prompt token usage"):
                OllamaClient(BASE_URL).generate("qwen", "p", "s", local_only=True,
                                               options={"num_ctx": 300, "num_predict": 10})


# ---------------------------------------------------------------------------
# chat_completion
# ---------------------------------------------------------------------------

class TestChatCompletion:
    MESSAGES = [
        {"role": "system", "content": "Return JSON only."},
        {"role": "user", "content": "Make a deck about dogs."},
    ]

    def test_chat_completion_returns_content_string(self):
        client = OllamaClient(BASE_URL)
        mock_resp = _mock_response(200, {"message": {"content": '{"slides": []}'}, "done_reason": "stop"})
        with patch("app.services.ollama_client.requests.post", return_value=mock_resp):
            result = client.chat_completion(self.MESSAGES, "llama3")
        assert result == '{"slides": []}'

    def test_chat_completion_timeout_raises_ollama_timeout_error(self):
        client = OllamaClient(BASE_URL)
        with patch("app.services.ollama_client.requests.post", side_effect=requests.Timeout("timed out")):
            with pytest.raises(OllamaTimeoutError):
                client.chat_completion(self.MESSAGES, "llama3")

    def test_chat_completion_connection_error_raises_ollama_connection_error(self):
        client = OllamaClient(BASE_URL)
        with patch("app.services.ollama_client.requests.post", side_effect=requests.ConnectionError("refused")):
            with pytest.raises(OllamaConnectionError):
                client.chat_completion(self.MESSAGES, "llama3")

    def test_chat_completion_non_200_raises_ollama_generation_error(self):
        client = OllamaClient(BASE_URL)
        mock_resp = _mock_response(500, {})
        mock_resp.text = "Internal Server Error"
        with patch("app.services.ollama_client.requests.post", return_value=mock_resp):
            with pytest.raises(OllamaGenerationError):
                client.chat_completion(self.MESSAGES, "llama3")

    def test_chat_completion_missing_message_raises_ollama_generation_error(self):
        client = OllamaClient(BASE_URL)
        mock_resp = _mock_response(200, {"model": "llama3"})  # no "message" key
        with patch("app.services.ollama_client.requests.post", return_value=mock_resp):
            with pytest.raises(OllamaGenerationError):
                client.chat_completion(self.MESSAGES, "llama3")

    def test_chat_completion_max_tokens_included_in_body(self):
        client = OllamaClient(BASE_URL)
        mock_resp = _mock_response(200, {"message": {"content": '{"slides": []}'}, "done_reason": "stop"})
        with patch("app.services.ollama_client.requests.post", return_value=mock_resp) as mock_post:
            client.chat_completion(self.MESSAGES, "llama3", max_tokens=512)
        body = mock_post.call_args[1]["json"]
        assert body["options"]["num_predict"] == 512

    def test_chat_completion_max_tokens_absent_when_none(self):
        client = OllamaClient(BASE_URL)
        mock_resp = _mock_response(200, {"message": {"content": '{"slides": []}'}, "done_reason": "stop"})
        with patch("app.services.ollama_client.requests.post", return_value=mock_resp) as mock_post:
            client.chat_completion(self.MESSAGES, "llama3", max_tokens=None)
        body = mock_post.call_args[1]["json"]
        assert "num_predict" not in body["options"]

    def test_chat_completion_format_present_when_json_mode_true(self):
        """Default (json_mode=True) asks Ollama for JSON output."""
        client = OllamaClient(BASE_URL)
        mock_resp = _mock_response(200, {"message": {"content": '{"slides": []}'}, "done_reason": "stop"})
        with patch("app.services.ollama_client.requests.post", return_value=mock_resp) as mock_post:
            client.chat_completion(self.MESSAGES, "llama3")  # default json_mode
        body = mock_post.call_args[1]["json"]
        assert body["format"] == "json"

    def test_chat_completion_format_absent_when_json_mode_false(self):
        """Opt-out (json_mode=False) omits format from the body so Ollama does
        not apply grammar-constrained decoding — the path gemma4 degenerates inside."""
        client = OllamaClient(BASE_URL)
        mock_resp = _mock_response(200, {"message": {"content": '{"slides": []}'}, "done_reason": "stop"})
        with patch("app.services.ollama_client.requests.post", return_value=mock_resp) as mock_post:
            client.chat_completion(self.MESSAGES, "llama3", json_mode=False)
        body = mock_post.call_args[1]["json"]
        assert "format" not in body

    def test_chat_completion_uses_the_native_endpoint_with_its_own_window(self):
        """Ollama's default window on cards under 24 GB truncates a slide deck."""
        mock_resp = _mock_response(200, {"message": {"content": "{}"}, "done_reason": "stop"})
        with patch("app.services.ollama_client.requests.post", return_value=mock_resp) as mock_post:
            OllamaClient(BASE_URL).chat_completion(self.MESSAGES, "gemma4:12b")
        assert mock_post.call_args[0][0] == BASE_URL + "/api/chat"
        body = mock_post.call_args[1]["json"]
        assert body["think"] is False and body["stream"] is False
        assert body["options"] == {"num_ctx": 16384, "temperature": 0.3}


# ---------------------------------------------------------------------------
# Window and graphics-card fit
# ---------------------------------------------------------------------------

class TestCardFit:
    @patch("app.services.ollama_client.requests.post")
    def test_context_length_uses_the_models_architecture(self, mock_post: MagicMock) -> None:
        mock_post.return_value = _mock_response(200, {"model_info": {
            "general.architecture": "gemma4", "gemma4.context_length": 262144}})
        assert OllamaClient(BASE_URL).get_context_length("gemma4:12b") == 262144

    @patch("app.services.ollama_client.requests.post")
    def test_unknown_context_length_is_zero(self, mock_post: MagicMock) -> None:
        mock_post.return_value = _mock_response(200, {"details": {}})
        assert OllamaClient(BASE_URL).get_context_length("other") == 0
        mock_post.side_effect = requests.ConnectionError("refused")
        assert OllamaClient(BASE_URL).get_context_length("other") == 0

    @pytest.mark.parametrize("entry,want", [
        ({"name": "m:12b", "size": 100, "size_vram": 100}, True),
        ({"name": "m:12b", "size": 100, "size_vram": 94}, False),
        ({"name": "m:12b", "size": 100, "size_vram": 0}, False),
        ({"name": "other", "size": 100, "size_vram": 100}, None),
        ({"name": "m:12b"}, None),
    ])
    @patch("app.services.ollama_client.requests.get")
    def test_is_on_card_compares_total_and_graphics_memory(self, mock_get, entry, want) -> None:
        mock_get.return_value = _mock_response(200, {"models": [entry]})
        assert OllamaClient(BASE_URL).is_on_card("m:12b") is want

    @patch("app.services.ollama_client.requests.get")
    @patch("app.services.ollama_client.requests.post")
    def test_load_on_card_sends_no_prompt(self, mock_post, mock_get) -> None:
        mock_post.return_value = _mock_response(200, {"done": True, "done_reason": "load"})
        mock_get.return_value = _mock_response(200, {"models": [
            {"name": "m:latest", "size": 10, "size_vram": 10}]})
        assert OllamaClient(BASE_URL).load_on_card("m", 65536)
        assert mock_post.call_args[1]["json"] == {
            "model": "m", "stream": False, "options": {"num_ctx": 65536}}

    @patch("app.services.ollama_client.requests.post")
    def test_load_failures_mean_it_does_not_fit(self, mock_post: MagicMock) -> None:
        mock_post.return_value = _mock_response(500, {})
        assert not OllamaClient(BASE_URL).load_on_card("m", 65536)
        mock_post.side_effect = requests.Timeout("slow")
        assert not OllamaClient(BASE_URL).load_on_card("m", 65536)


# ---------------------------------------------------------------------------
# Poll timeouts (Q5): discovery calls accept a short per-call timeout
# ---------------------------------------------------------------------------

class TestPollTimeouts:
    @patch("app.services.ollama_client.requests.get")
    def test_check_connection_uses_poll_timeout_constant(self, mock_get: MagicMock) -> None:
        mock_get.return_value = _mock_response(200)
        OllamaClient(BASE_URL).check_connection()
        assert mock_get.call_args.kwargs["timeout"] == OLLAMA_POLL_TIMEOUT_S

    @patch("app.services.ollama_client.requests.get")
    def test_get_models_forwards_timeout(self, mock_get: MagicMock) -> None:
        mock_get.return_value = _mock_response(200, {"models": []})
        OllamaClient(BASE_URL).get_models(timeout=OLLAMA_POLL_TIMEOUT_S)
        assert mock_get.call_args.kwargs["timeout"] == OLLAMA_POLL_TIMEOUT_S

    @patch("app.services.ollama_client.requests.get")
    def test_get_running_model_forwards_timeout(self, mock_get: MagicMock) -> None:
        mock_get.return_value = _mock_response(200, {"models": []})
        OllamaClient(BASE_URL).get_running_model(timeout=OLLAMA_POLL_TIMEOUT_S)
        assert mock_get.call_args.kwargs["timeout"] == OLLAMA_POLL_TIMEOUT_S

    @patch("app.services.ollama_client.requests.post")
    def test_get_model_params_forwards_timeout(self, mock_post: MagicMock) -> None:
        mock_post.return_value = _mock_response(
            200, {"modelinfo": {"general.parameter_count": 7000000000}}
        )
        OllamaClient(BASE_URL).get_model_params("llama3", timeout=OLLAMA_POLL_TIMEOUT_S)
        assert mock_post.call_args.kwargs["timeout"] == OLLAMA_POLL_TIMEOUT_S
