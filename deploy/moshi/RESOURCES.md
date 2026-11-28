# Moshi GPU resources on Qovery

Sizing for the two Kyutai workers. The app-level **GPU units** field is a
request; Qovery has no per-app VRAM field. The GPU node pool's instance type
decides how much VRAM each unit has.

## Live check before deploying

`continuum-api-service` currently reports:

```json
{"gpu": 1, "maximum_gpu": 0, "cpu": 4000, "memory": 16384}
```

It is the FastAPI backend, not a Moshi worker: it has no CUDA/Moshi image and
does not use the GPU. Move the GPU request to the new workers and set the API
back to:

| Service | GPU | vCPU | RAM |
|---|---:|---:|---:|
| `continuum-api-service` | **0** | 500–1000m | 1024–2048 MiB |

`maximum_gpu: 0` on the current app must be checked. If it is a cap, set it to
at least `1`; if the cluster GPU pool is not enabled, the pod will not schedule
even with `gpu: 1`.

## Model footprint

Measured from the Hugging Face repositories on 2026-11-28:

| Model | Files | Download | Licence |
|---|---|---:|---|
| `kyutai/stt-1b-en_fr` | model + Mimi + tokenizer | **2.36 GB** | CC-BY 4.0 |
| `kyutai/tts-1.6b-en_fr` | model + Mimi/tokenizer | **4.07 GB** | CC-BY 4.0 |
| `kyutai/tts-voices` | full repo; one voice is enough | 0.63 GB | see model card |

These are download sizes, not peak VRAM. Add PyTorch/CUDA context, activations
and a batch. A 24 GB L4/A10G is the recommended class for one model per app.

## Recommended Qovery services

| | `continuum-stt-gpu` | `continuum-tts-gpu` |
|---|---|---|
| GPU units | **1** | **1** |
| GPU VRAM | **24 GB** (L4/A10G) | **24 GB** (L4/A10G) |
| vCPU | **4000m** | **4000m** |
| RAM | **16384 MiB** | **16384 MiB** |
| Model | STT 1B | TTS 1.8B |
| Storage | 16 GiB cache (`HF_HOME`) | 16 GiB cache (`HF_HOME`) |
| Min / max | **1 / 2** (warm for live) | **0 / 2** with KEDA; 1 / 2 without |
| Port | 8080 public (`/health`, `/transcribe`) | none public; queue worker |
| Latency | must be warm before a call | cold start is acceptable for suivi |

### If the node is 4 vCPU / 16 GiB

`g6.xlarge` and `g5.xlarge` are 4 vCPU / 16 GiB before Kubernetes system
overhead. A 4000m/16384 request can fail to schedule. Use:

- **3500m / 14336 MiB** on a 4 vCPU / 16 GiB node, or
- **4000m / 16384 MiB** on an 8 vCPU / 32 GiB node (`g6.2xlarge`,
  `g5.2xlarge`).

The 24 GB figure is the GPU's VRAM, not the service's `memory` field.

### Combined single app (not recommended)

If STT and TTS must share one container:

| | Value |
|---|---:|
| GPU units | 1 |
| VRAM | **24 GB minimum**, 48 GB recommended for concurrency |
| vCPU | 6000m |
| RAM | 24576 MiB |
| Storage | 24 GiB |

Two apps are safer: separate model load, independent scaling, and a crash in
TTS cannot take down live STT.

## Qovery API shape

Fields observed on the live application object:

```json
{
  "cpu": 4000,
  "memory": 16384,
  "gpu": 1,
  "maximum_gpu": 1,
  "min_running_instances": 1,
  "max_running_instances": 2
}
```

- `cpu` is millicores; `4000` = 4 vCPU.
- `memory` is MiB; `16384` = 16 GiB.
- `gpu` is the number of GPU units requested.
- `maximum_gpu` must be at least `gpu`; the live API currently shows `0` on
  the API service, so verify this before relying on a GPU allocation.

For a GPU app, set `ports` to the model server port only on the live STT app.
The TTS app is a queue worker: no public port, KEDA controls replicas.

## KEDA / serverless

App-level GPU approval does **not** enable KEDA. KEDA is a cluster add-on.
Without it, TTS cannot scale 0→1; keep `min_running_instances: 1` and pay for a
warm GPU.

With KEDA enabled, use the built-in `postgresql` scaler and a queue table that
stores only job metadata/transient text (no audio, transcript or generated
speech). Set `minReplicaCount: 0`, a small `maxReplicaCount`, and a short
`cooldownPeriod`. STT stays at 1 for call latency.

## Verification

1. Set the GPU service, deploy, and inspect the pod/container:
   `nvidia-smi` must list the GPU and driver.
2. `GET /health` must report the model loaded and warm.
3. Run one French sample through `/transcribe`; check `Kardégic` with
   `bias_terms`.
4. Check peak VRAM with `nvidia-smi` after the first request. If it exceeds
   ~20 GB, split the models or lower the batch.
5. Scale TTS from 0 to 1 with a queued job, then back to 0 after cooldown.
