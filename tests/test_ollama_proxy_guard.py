"""Regression tests ensuring proxied Ollama endpoints are never counted as local disk usage."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from fixos.diagnostics.service_cleanup import ServiceCleaner


class _FakeResponse:
    def __init__(self, payload: dict, headers: dict[str, str] | None = None):
        self._body = json.dumps(payload).encode("utf-8")
        self.headers = headers or {}

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def test_list_ollama_models_rejects_oqllm_proxy_headers():
    fake = _FakeResponse(
        {"models": [{"name": "llava:13b", "size": 8_000_000_000, "modified_at": "2025-12-10T00:00:00Z"}]},
        headers={"x-oqllm-route": "ollama-native", "x-uribus-trace-id": "ub_test"},
    )
    with patch("urllib.request.urlopen", return_value=fake):
        with pytest.raises(ValueError, match="routing proxy header"):
            ServiceCleaner.list_ollama_models()


def test_list_ollama_models_accepts_native_ollama_response():
    fake = _FakeResponse(
        {"models": [{"name": "qwen3.5:4b", "size": 3_300_000_000, "modified_at": "2026-12-15T00:00:00Z"}]},
        headers={"content-type": "application/json"},
    )
    with patch("urllib.request.urlopen", return_value=fake):
        models = ServiceCleaner.list_ollama_models()
    assert len(models) == 1
    assert models[0]["name"] == "qwen3.5:4b"
    assert models[0]["size_bytes"] == 3_300_000_000
