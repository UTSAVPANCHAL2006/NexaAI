"""The customer must never see a stack trace, file path or exception text."""

import os

import pytest

os.environ.setdefault("OPENAI_API_KEY", "sk-invalid")
os.environ.setdefault("QDRANT_URL", "http://127.0.0.1:1")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:1")

from fastapi.testclient import TestClient  # noqa: E402

import app.config.config as config  # noqa: E402

config.OPENAI_API_KEY = config.OPENAI_API_KEY or "sk-invalid"   # never called in these tests
config.QDRANT_URL = "http://127.0.0.1:1"                          # unreachable -> BM25 only
import app.api as api  # noqa: E402


@pytest.fixture
def client():
    return TestClient(api.app)


def test_agent_crash_shows_a_safe_message(client, monkeypatch):
    def crash(**kwargs):
        raise RuntimeError("UnifiedClassifierNode Failed | File: /app/app/agents/nodes/unified_node.py")

    monkeypatch.setattr(api.graph, "prepare", crash)
    r = client.post("/chat", json={"ticket": "balance of ACC-1007", "thread_id": "err-1"})
    assert r.status_code == 500
    assert r.text == api.SAFE_ERROR
    assert "File:" not in r.text and "Failed" not in r.text


def test_too_long_or_empty_message_is_rejected(client):
    assert client.post("/chat", json={"ticket": "a" * 2001, "thread_id": "len-1"}).status_code == 422
    assert client.post("/chat", json={"ticket": "", "thread_id": "len-2"}).status_code == 422
