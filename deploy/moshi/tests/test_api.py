from fastapi.testclient import TestClient

from app.main import create_app


class FakeStt:
    warm = True

    def transcribe(self, payload, language="fr", bias_terms=""):
        assert payload == b"RIFF-fake"
        return {
            "text": "Jeanne a bien pris son Kardégic.",
            "language": language,
            "confidence": None,
            "bias_terms": bias_terms,
            "ms": 12,
        }


class FakeTts:
    warm = True

    def synthesize(self, text, voice=None):
        assert text == "Bonjour Jeanne"
        return b"RIFF-tts"


class FakeEngine:
    role = "both"
    warm = True
    error = None
    stt = FakeStt()
    tts = FakeTts()

    def health(self):
        return {
            "status": "ok",
            "warm": True,
            "role": "both",
            "device": "cuda",
            "stt": "kyutai/stt-1b-en_fr",
            "tts": "kyutai/tts-1.6b-en_fr",
            "stt_warm": True,
            "tts_warm": True,
            "error": None,
        }


def client() -> TestClient:
    return TestClient(create_app(engine=FakeEngine()))


def test_health_reports_warm_models():
    with client() as api:
        response = api.get("/health")
    assert response.status_code == 200
    assert response.json()["stt_warm"] is True
    assert response.json()["tts_warm"] is True


def test_transcribe_accepts_french_and_bias_terms():
    with client() as api:
        response = api.post(
            "/transcribe",
            files={"audio": ("sample.wav", b"RIFF-fake", "audio/wav")},
            data={"language": "fr", "bias_terms": "Kardégic"},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["text"] == "Jeanne a bien pris son Kardégic."
    assert body["language"] == "fr"
    assert body["bias_terms"] == "Kardégic"


def test_transcribe_rejects_empty_audio():
    with client() as api:
        response = api.post(
            "/transcribe",
            files={"audio": ("sample.wav", b"", "audio/wav")},
        )
    assert response.status_code == 422


def test_synthesize_returns_wav():
    with client() as api:
        response = api.post("/synthesize", json={"text": "Bonjour Jeanne"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert response.content == b"RIFF-tts"


def test_synthesize_rejects_empty_text():
    with client() as api:
        response = api.post("/synthesize", json={"text": ""})
    assert response.status_code == 422


def test_health_is_503_until_engine_is_warm():
    class Loading(FakeEngine):
        warm = False

        def health(self):
            body = super().health()
            body.update(warm=False, status="loading")
            return body

    with TestClient(create_app(engine=Loading())) as api:
        response = api.get("/health")
    assert response.status_code == 503
