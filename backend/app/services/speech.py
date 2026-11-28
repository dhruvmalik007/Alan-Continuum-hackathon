"""Client for the team's speech worker (`deploy/moshi`): Kyutai speech-to-text and text-to-speech.

`POST /transcribe` takes a recording and answers `{"text": ...}`; `POST /synthesize` takes
`{"text": ...}` and answers a WAV file. The worker decides nothing: it only hears and speaks.

Standard library only, so the image needs no extra package. Neither the recording, the
words nor the worker's own error text is logged or passed on.
"""

import http.client
import json
import logging
import uuid
from urllib.parse import urlsplit

from app.core.errors import ServiceUnavailableError

log = logging.getLogger("continuum.speech")

# One utterance is at most 60 s; the worker pads it with a few seconds of silence.
DEFAULT_TIMEOUT_SECONDS = 30.0


class SpeechUnavailableError(ServiceUnavailableError):
    """The worker is down, slow, or answered something that is not speech or text."""

    reason = "speech_unavailable"

    def __init__(self) -> None:
        super().__init__("Service vocal momentanément indisponible.", hint="Réessayez.")


class SpeechClient:
    def __init__(self, base_url: str, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> None:
        parts = urlsplit(base_url)
        self._secure = parts.scheme == "https"
        self._host = parts.hostname or ""
        self._port = parts.port
        self._prefix = parts.path.rstrip("/")
        self._timeout = timeout

    def _post(self, path: str, body: bytes, content_type: str) -> tuple[str, bytes]:
        """One POST. Returns (content type, body) of a 200; anything else is unavailable."""
        connect = http.client.HTTPSConnection if self._secure else http.client.HTTPConnection
        connection = connect(self._host, self._port, timeout=self._timeout)
        try:
            connection.request(
                "POST", self._prefix + path, body=body, headers={"Content-Type": content_type}
            )
            response = connection.getresponse()
            payload = response.read()
        except (OSError, http.client.HTTPException) as exc:
            # The type only: the message of a network error can quote the address.
            log.warning("speech worker unreachable", extra={"error": type(exc).__name__})
            raise SpeechUnavailableError from None
        finally:
            connection.close()
        if response.status != 200:
            # The status code is dynamic, so it never enters a structured log field: the
            # privacy scan only allows a literal or an exception type name there.
            log.warning("speech worker refused")
            raise SpeechUnavailableError
        return response.getheader("Content-Type") or "", payload

    def transcribe(self, audio: bytes, language: str | None = None) -> str:
        """The words in a recording, on one line. An empty string means nothing was heard."""
        boundary = uuid.uuid4().hex
        fields = [
            b'Content-Disposition: form-data; name="audio"; filename="utterance.wav"\r\n'
            b"Content-Type: audio/wav\r\n\r\n" + audio
        ]
        if language:
            fields.append(
                b'Content-Disposition: form-data; name="language"\r\n\r\n' + language.encode()
            )
        edge = b"--" + boundary.encode()
        body = b"".join(edge + b"\r\n" + field + b"\r\n" for field in fields) + edge + b"--\r\n"
        _, payload = self._post("/transcribe", body, f"multipart/form-data; boundary={boundary}")
        try:
            text = json.loads(payload)["text"]
        except (ValueError, KeyError, TypeError):
            log.warning("speech worker answered nonsense", extra={"error": "bad_transcript"})
            raise SpeechUnavailableError from None
        if not isinstance(text, str):
            log.warning("speech worker answered nonsense", extra={"error": "bad_transcript"})
            raise SpeechUnavailableError
        return " ".join(text.split())

    def synthesize(self, text: str) -> bytes:
        """The sentence as a WAV file."""
        content_type, audio = self._post(
            "/synthesize", json.dumps({"text": text}).encode(), "application/json"
        )
        if not audio or not content_type.startswith("audio/"):
            log.warning("speech worker answered nonsense", extra={"error": "bad_audio"})
            raise SpeechUnavailableError
        return audio
