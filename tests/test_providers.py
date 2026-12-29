"""How requests leave the machine, checked against a local stand-in server."""

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from hirepilot.config import Settings
from hirepilot.llm.exceptions import LLMError
from hirepilot.llm.factory import get_llm_provider
from hirepilot.llm.gemini import GeminiProvider
from hirepilot.llm.rate_limiter import SlidingWindowRateLimiter

KEY = "stand-in-key-" + "1234567890"


class Fake(BaseHTTPRequestHandler):
    seen: list[tuple[str, str | None]] = []
    reply: dict = {}

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        Fake.seen.append((self.path, self.headers.get("x-goog-api-key")))
        data = json.dumps(Fake.reply).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def gemini(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(GeminiProvider, "BASE_URL", f"http://127.0.0.1:{server.server_port}/models")
    Fake.seen = []
    Fake.reply = {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}
    yield GeminiProvider(api_key=KEY)
    server.shutdown()
    server.server_close()


def test_key_is_sent_as_a_header_and_never_logged(gemini, caplog):
    with caplog.at_level(logging.DEBUG):
        assert gemini.complete("hi").content == "ok"
    path, header = Fake.seen[0]
    assert header == KEY and KEY not in path
    assert KEY not in caplog.text


def test_an_empty_answer_is_an_error_not_an_empty_draft(gemini):
    Fake.reply = {"candidates": [{"content": {"parts": []}, "finishReason": "MAX_TOKENS"}]}
    with pytest.raises(LLMError, match="MAX_TOKENS"):
        gemini.complete("hi")


def test_provider_chain_adds_groq_only_with_a_key():
    without = get_llm_provider(Settings(_env_file=None, gemini_api_key="x", groq_api_key=None))
    assert [without.primary.model, without.fallback.model] == ["gemini-3.8-flash", "gemini-3.5-flash-lite"]
    with_groq = get_llm_provider(Settings(_env_file=None, gemini_api_key="x", groq_api_key="y"))
    assert with_groq.fallback.model == "openai/gpt-oss-120b"
    assert with_groq.primary.fallback.model == "gemini-3.5-flash-lite"


def test_a_full_rate_window_is_waited_out_not_failed(gemini):
    gemini.rate_limiter = SlidingWindowRateLimiter(max_requests=1, window_seconds=0.5)
    gemini.timeout_seconds = 0.1  # shorter than the window
    assert [gemini.complete("a").content, gemini.complete("b").content] == ["ok", "ok"]
