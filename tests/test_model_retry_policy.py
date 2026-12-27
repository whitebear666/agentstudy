import io
from urllib.error import HTTPError

import pytest

import command_parser
import prefs_extractor
from llm_qwen import QwenAPIError, is_non_retryable_model_error


def failure(status):
    error = QwenAPIError("private provider response")
    error.__cause__ = HTTPError("https://example.test", status, "private", {}, io.BytesIO())
    return error


@pytest.mark.parametrize("status, permanent", [(400, True), (401, True), (403, True),
                                              (429, False), (503, False)])
def test_retry_policy(status, permanent):
    assert is_non_retryable_model_error(failure(status)) is permanent


@pytest.mark.parametrize("module, function, error", [
    (command_parser, command_parser.parse_command_with_qwen, command_parser.CommandParseError),
    (prefs_extractor, prefs_extractor.extract_prefs_with_qwen, prefs_extractor.PrefsExtractError),
    (prefs_extractor, prefs_extractor.extract_prefs_update_with_qwen, prefs_extractor.PrefsExtractError),
])
def test_permanent_error_stops_retries(monkeypatch, module, function, error):
    class Client:
        calls = 0

        def generate(self, **kwargs):
            self.calls += 1
            raise failure(400)

    client = Client()
    monkeypatch.setattr(module, "get_qwen_client", lambda: client)
    with pytest.raises(error):
        function("你好", retries=3)
    assert client.calls == 1
