"""Ollama is tested against a small fake server that speaks Ollama's protocol.
No real model is involved, so this proves our code, not the quality of any model."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.config import get_settings
from app.llm.providers import OllamaProvider, ProviderError
from tests.conftest import SHOP


class FakeOllama(BaseHTTPRequestHandler):
    mode = "ok"
    last_request = None

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers["Content-Length"])
        FakeOllama.last_request = json.loads(self.rfile.read(length))
        mode = FakeOllama.mode
        if mode == "missing_model":
            return self._send(404, b'{"error":"model not found"}')
        if mode == "error":
            return self._send(500, b"boom")
        if mode == "garbage":
            return self._send(200, b"<html>not json</html>")
        if mode == "empty":
            return self._send(200, json.dumps({"message": {"content": "  "}}).encode())
        payload = {"message": {"role": "assistant", "content": "Real-looking answer"},
                   "prompt_eval_count": 123, "eval_count": 45}
        if mode == "no_counts":
            del payload["prompt_eval_count"], payload["eval_count"]
        self._send(200, json.dumps(payload).encode())

    def _send(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def ollama(monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), FakeOllama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(get_settings(), "ollama_url", f"http://127.0.0.1:{server.server_port}")
    FakeOllama.mode = "ok"
    yield FakeOllama
    server.shutdown()


def test_success_uses_exact_token_counts_and_costs_nothing(client, make_tenant, ollama, monkeypatch):
    monkeypatch.setattr(get_settings(), "llm_chain", "ollama/llama3.2:3b")
    owner = make_tenant("o@example.com")
    business = client.post(f"{owner.url}/businesses", json=SHOP, headers=owner.headers).json()
    tasks = client.post(f"{owner.url}/businesses/{business['id']}/plan", headers=owner.headers).json()
    task = next(t for t in tasks if t["title"] == "Keyword research")
    done = client.post(f"{owner.url}/tasks/{task['id']}/run", headers=owner.headers).json()
    assert done["status"] == "completed" and done["result"]["text"] == "Real-looking answer"
    line = client.get(f"{owner.url}/ai-usage", headers=owner.headers).json()["by_model"][0]
    assert (line["provider"], line["model"]) == ("ollama", "llama3.2:3b")
    assert (line["tokens_in"], line["tokens_out"], line["cost_usd"]) == (123, 45, 0)
    sent = ollama.last_request
    assert sent["model"] == "llama3.2:3b" and sent["stream"] is False
    assert [m["role"] for m in sent["messages"]] == ["system", "user"]
    assert "Meri Dukaan" not in sent["messages"][0]["content"]  # business data stays in the user part


def test_missing_counts_fall_back_to_estimate(ollama):
    ollama.mode = "no_counts"
    result = OllamaProvider().complete("m", "system", "prompt")
    assert result.tokens_in > 0 and result.tokens_out > 0


@pytest.mark.parametrize("mode,message", [
    ("missing_model", "ollama pull"), ("error", "error 500"),
    ("garbage", "unexpected format"), ("empty", "empty answer")])
def test_bad_answers_become_provider_errors(ollama, mode, message):
    ollama.mode = mode
    with pytest.raises(ProviderError, match=message):
        OllamaProvider().complete("m", "s", "p")


def test_ollama_not_running_is_a_clear_error_and_falls_back(client, make_tenant, monkeypatch):
    monkeypatch.setattr(get_settings(), "ollama_url", "http://127.0.0.1:1")  # nothing listens here
    with pytest.raises(ProviderError, match="not reachable"):
        OllamaProvider().complete("m", "s", "p")
    monkeypatch.setattr(get_settings(), "llm_chain", "ollama/llama3.2:3b,mock/mock-free")
    owner = make_tenant("o@example.com")
    business = client.post(f"{owner.url}/businesses", json=SHOP, headers=owner.headers).json()
    tasks = client.post(f"{owner.url}/businesses/{business['id']}/plan", headers=owner.headers).json()
    task = next(t for t in tasks if t["title"] == "Keyword research")
    done = client.post(f"{owner.url}/tasks/{task['id']}/run", headers=owner.headers).json()
    assert done["status"] == "completed" and "MOCK OUTPUT" in done["result"]["text"]
