"""The client for the team's speech worker: a recording in, words out; words in, audio out."""

import json
import threading
import time
from email import message_from_bytes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.services.speech import SpeechClient, SpeechUnavailableError

RECORDING = b"RIFF\x00\x01\xfffake-recording"
SPOKEN = b"RIFF\x00\x02\xfefake-speech"


class Worker(ThreadingHTTPServer):
    """A stand-in for the speech worker, on loopback. It records what it was sent."""

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.seen: list[tuple[str, str, bytes]] = []
        self.reply: tuple[int, str, bytes] = (200, "application/json", b"{}")
        self.delay = 0.0

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"

    def handle_error(self, request, client_address) -> None:
        """A caller that gave up early is expected in the timeout test."""


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.seen.append((self.path, self.headers["Content-Type"], body))
        time.sleep(self.server.delay)
        status, content_type, payload = self.server.reply
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args) -> None:
        """Keep the test output quiet."""


@pytest.fixture
def worker():
    server = Worker()
    # A short poll keeps shutdown, and so every test, fast.
    serving = {"target": server.serve_forever, "kwargs": {"poll_interval": 0.01}}
    threading.Thread(**serving, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def form_parts(content_type: str, body: bytes) -> dict:
    """The fields of a multipart form, as any server would read them."""
    message = message_from_bytes(b"Content-Type: " + content_type.encode() + b"\r\n\r\n" + body)
    return {part.get_param("name", header="content-disposition"): part for part in message.walk()}


def test_transcribe_uploads_the_recording_and_returns_the_words(worker):
    worker.reply = (
        200,
        "application/json",
        json.dumps(
            {"text": "  Could my daughter\n call me? ", "language": "en", "confidence": None}
        ).encode(),
    )

    words = SpeechClient(worker.url).transcribe(RECORDING, "en")

    assert words == "Could my daughter call me?"
    [(path, content_type, body)] = worker.seen
    assert path == "/transcribe"
    assert content_type.startswith("multipart/form-data; boundary=")
    parts = form_parts(content_type, body)
    assert parts["audio"].get_payload(decode=True) == RECORDING
    assert parts["audio"].get_filename() == "utterance.wav"
    assert parts["audio"].get_content_type() == "audio/wav"
    assert parts["language"].get_payload(decode=True) == b"en"


def test_transcribe_leaves_the_language_to_the_worker_when_none_is_given(worker):
    worker.reply = (200, "application/json", b'{"text": "Bonjour"}')

    assert SpeechClient(worker.url).transcribe(RECORDING) == "Bonjour"

    [(_, content_type, body)] = worker.seen
    assert "language" not in form_parts(content_type, body)


def test_synthesize_sends_the_sentence_and_returns_the_audio(worker):
    worker.reply = (200, "audio/wav", SPOKEN)

    audio = SpeechClient(worker.url + "/").synthesize("Appelez le 15 ou le 112.")

    assert audio == SPOKEN
    [(path, content_type, body)] = worker.seen
    assert path == "/synthesize"
    assert content_type == "application/json"
    assert json.loads(body) == {"text": "Appelez le 15 ou le 112."}


@pytest.mark.parametrize(
    "reply",
    [
        (503, "application/json", b'{"detail": "STT model is not warm"}'),
        (500, "text/plain", b"Traceback: secret internals"),
        (200, "application/json", b"not json"),
        (200, "application/json", b'{"words": "wrong key"}'),
        (200, "application/json", b'{"text": 7}'),
    ],
)
def test_a_worker_that_fails_or_answers_nonsense_is_unavailable(worker, reply):
    worker.reply = reply

    with pytest.raises(SpeechUnavailableError) as raised:
        SpeechClient(worker.url).transcribe(RECORDING, "fr")

    # The patient sees `detail`: fixed copy, never the worker's own message.
    assert raised.value.status_code == 503
    assert raised.value.reason == "speech_unavailable"
    assert raised.value.detail == "Service vocal momentanément indisponible."


@pytest.mark.parametrize(
    "reply",
    [
        (422, "application/json", b'{"detail": "too long"}'),
        (200, "application/json", b'{"audio": "not audio"}'),
        (200, "audio/wav", b""),
    ],
)
def test_synthesize_fails_the_same_way(worker, reply):
    worker.reply = reply

    with pytest.raises(SpeechUnavailableError):
        SpeechClient(worker.url).synthesize("Bonjour")


def test_a_slow_worker_times_out(worker):
    worker.reply = (200, "application/json", b'{"text": "too late"}')
    worker.delay = 1.0

    started = time.monotonic()
    with pytest.raises(SpeechUnavailableError):
        SpeechClient(worker.url, timeout=0.2).transcribe(RECORDING)

    assert time.monotonic() - started < 0.9


def test_a_worker_that_is_down_is_unavailable():
    stopped = Worker()
    url = stopped.url
    stopped.server_close()

    with pytest.raises(SpeechUnavailableError):
        SpeechClient(url, timeout=1).transcribe(RECORDING)


def test_voice_service_url_is_checked_at_startup(monkeypatch):
    assert Settings().voice_service_url is None

    monkeypatch.setenv("VOICE_SERVICE_URL", " https://speech.example.test/base/ ")
    assert Settings().voice_service_url == "https://speech.example.test/base"

    monkeypatch.setenv("VOICE_SERVICE_URL", "")
    assert Settings().voice_service_url is None

    for bad in (
        "ftp://speech.example.test",
        "speech.example.test",
        "https://user:pw@speech.example.test",
        "https://speech.example.test/?key=1",
    ):
        monkeypatch.setenv("VOICE_SERVICE_URL", bad)
        with pytest.raises(ValidationError):
            Settings()
