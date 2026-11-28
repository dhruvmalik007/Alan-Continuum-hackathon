# continuum-moshi-gpu

One warm Qovery GPU service with Kyutai STT and TTS (Moshi-family DSM
implementations):

- `GET /health` — model/GPU readiness; 503 until both models are warm.
- `POST /transcribe` — multipart `audio` (60 s / 10 MB), `language=fr`,
  `bias_terms`; returns `{text, language, confidence, ms}`.
- `POST /synthesize` — JSON `{text, voice?}`; returns `audio/wav`.

Models are downloaded from Hugging Face into `HF_HOME=/cache` at startup.
STT is `kyutai/stt-1b-en_fr` (2.36 GB); TTS is `kyutai/tts-1.6b-en_fr`
(4.07 GB), both CC-BY 4.0. No audio is written to durable storage.

## Static GPU approval

Qovery's CLI has no `--gpu` flag on `application update`; the static,
per-service approval is the application payload through `qovery api`:

```bash
qovery api environment/<environment-id>/application \
  --method POST --input deploy/moshi/qovery-app.json
```

The payload must contain `"gpu": 1` and `"maximum_gpu": 1`, alongside
`cpu`/`memory`. `gpu` requests units; VRAM comes from the GPU node pool
(24 GB L4/A10G). See `RESOURCES.md`.

## Build and run locally

```bash
uv run --python 3.12 --with-requirements requirements-dev.txt pytest -q
docker build -f deploy/moshi/Dockerfile -t continuum-moshi-gpu:local .
```

The real image needs a CUDA GPU; `/health` stays 503 until both models load.

## Qovery app

| | |
|---|---|
| App | `continuum-moshi-gpu` |
| Branch | `feat/moshi-gpu-queue` |
| Root path | `/deploy/moshi` |
| Dockerfile | `Dockerfile` |
| GPU | 1 unit, 24 GB class |
| vCPU / RAM | 4000m / 16384 MiB |
| Replicas | 1 warm |
| Port | 8080 public |
| Health | `GET /health`, 300 s initial delay |
| Storage | 30 GiB ephemeral for HF cache |

`maximum_gpu` must be at least 1. The API service must not hold a GPU; see
`RESOURCES.md`.
