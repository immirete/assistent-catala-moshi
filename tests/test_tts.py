"""Tests del adaptador TTS (contracte tts-api i servidor Flask matxa-web)."""
import asyncio
import json
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

import pytest

from backend import services
from backend.config import settings

FAKE_WAV = b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00" + b"\x00" * 32


class _FakeTTSServer(BaseHTTPRequestHandler):
    def log_message(self, *args):  # silenciar logs durant els tests
        pass

    def _send(self, code: int, body: bytes, content_type: str):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        payload = self.rfile.read(length).decode("utf-8")
        if self.path == "/api/tts":
            data = json.loads(payload)
            assert data["type"] == "text" and data["text"]
            self._send(200, FAKE_WAV, "audio/wav")
        elif self.path == "/synthesize":
            form = parse_qs(payload)
            if form.get("text", [""])[0] == "ERROR":
                self._send(200, json.dumps({"error": "boom"}).encode(), "application/json")
                return
            self._send(200, json.dumps({"filename": "fake.wav"}).encode(), "application/json")
        else:
            self._send(404, b"not found", "text/plain")

    def do_GET(self):
        if self.path == "/audio/fake.wav":
            self._send(200, FAKE_WAV, "audio/wav")
        else:
            self._send(404, b"not found", "text/plain")


@pytest.fixture(scope="module")
def fake_server():
    server = HTTPServer(("127.0.0.1", 0), _FakeTTSServer)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_tts_mode_auto_detection():
    base = replace(settings)
    assert services.tts_mode(replace(base, matxa_api_mode="auto", matxa_api_url="http://x:8001/api/tts")) == "tts-api"
    assert services.tts_mode(replace(base, matxa_api_mode="auto", matxa_api_url="http://x:5001/synthesize")) == "matxa-web"
    assert services.tts_mode(replace(base, matxa_api_mode="tts-api", matxa_api_url="http://x:5001/synthesize")) == "tts-api"


def test_synthesize_tts_api(fake_server, monkeypatch):
    cfg = replace(settings, matxa_api_url=f"{fake_server}/api/tts", matxa_api_mode="auto", matxa_timeout=5)
    monkeypatch.setattr(services, "settings", cfg)
    assert asyncio.run(services.synthesize("Hola")) == FAKE_WAV


def test_synthesize_matxa_web(fake_server, monkeypatch):
    cfg = replace(settings, matxa_api_url=f"{fake_server}/synthesize", matxa_api_mode="auto", matxa_timeout=5)
    monkeypatch.setattr(services, "settings", cfg)
    assert asyncio.run(services.synthesize("Hola")) == FAKE_WAV


def test_synthesize_matxa_web_error(fake_server, monkeypatch):
    cfg = replace(settings, matxa_api_url=f"{fake_server}/synthesize", matxa_api_mode="auto", matxa_timeout=5)
    monkeypatch.setattr(services, "settings", cfg)
    with pytest.raises(RuntimeError, match="Matxa: boom"):
        asyncio.run(services.synthesize("ERROR"))
