"""Lazy Kyutai STT/TTS loaders.

Heavy imports stay inside ``load`` so the API can be imported in tests and the
container can report a useful error when the GPU or weights are unavailable.
"""

from __future__ import annotations

import itertools
import math
import tempfile
import threading
import time
from pathlib import Path


class SttEngine:
    repo = "kyutai/stt-1b-en_fr"

    def __init__(self, device: str = "cuda") -> None:
        self.device = device
        self.warm = False
        self._lock = threading.Lock()

    def load(self) -> None:
        import moshi.models
        import torch
        from moshi.models.loaders import CheckpointInfo

        info = CheckpointInfo.from_hf_repo(self.repo)
        self.mimi = info.get_mimi(device=self.device)
        self.tokenizer = info.get_text_tokenizer()
        self.lm = info.get_moshi(device=self.device, dtype=torch.bfloat16)
        self.lm.eval()
        self.mimi.eval()
        self.lm_gen = moshi.models.LMGen(self.lm, temp=0, temp_text=0.0)
        self.silence_prefix = float(info.stt_config.get("audio_silence_prefix_seconds", 1.0))
        self.audio_delay = float(info.stt_config.get("audio_delay_seconds", 5.0))
        self.padding_token_id = int(info.raw_config.get("text_padding_token_id", 3))
        self.warm = True

    def transcribe(self, wav_bytes: bytes, language: str = "fr", bias_terms: str = "") -> dict:
        import julius
        import sphn
        import torch

        started = time.perf_counter()
        with tempfile.NamedTemporaryFile(suffix=".wav") as handle:
            handle.write(wav_bytes)
            handle.flush()
            audio, sample_rate = sphn.read(handle.name)
        audio = torch.from_numpy(audio).to(self.device).mean(axis=0, keepdim=True)
        audio = julius.resample_frac(audio, sample_rate, self.mimi.sample_rate)
        if audio.shape[-1] % self.mimi.frame_size:
            pad = self.mimi.frame_size - audio.shape[-1] % self.mimi.frame_size
            audio = torch.nn.functional.pad(audio, (0, pad))

        silence = torch.zeros(
            (1, 1, self.mimi.frame_size), dtype=torch.float32, device=self.device
        )
        chunks = itertools.chain(
            itertools.repeat(silence, math.ceil(self.silence_prefix * self.mimi.frame_rate)),
            torch.split(audio[:, None], self.mimi.frame_size, dim=-1),
            itertools.repeat(silence, math.ceil(self.audio_delay * self.mimi.frame_rate)),
        )
        collected = []
        with torch.no_grad(), self._lock, self.mimi.streaming(1), self.lm_gen.streaming(1):
            for chunk in chunks:
                text_tokens = self.lm_gen.step(self.mimi.encode(chunk))
                if text_tokens is not None:
                    collected.append(text_tokens.detach())
            if not collected:
                return {
                    "text": "",
                    "language": language,
                    "confidence": 0.0,
                    "bias_terms": bias_terms or "",
                    "ms": round((time.perf_counter() - started) * 1000),
                }
            tokens = torch.concat(collected, dim=-1).detach().cpu().view(-1)
            text = self.tokenizer.decode(tokens[tokens > self.padding_token_id].numpy().tolist())
        return {
            "text": text.strip(),
            "language": language,
            "confidence": None,
            "bias_terms": bias_terms or "",
            "ms": round((time.perf_counter() - started) * 1000),
        }


class TtsEngine:
    default_voice = "expresso/ex03-ex01_happy_001_channel1_334s.wav"

    def __init__(self, device: str = "cuda") -> None:
        self.device = device
        self.warm = False
        self._lock = threading.Lock()

    def load(self) -> None:
        from moshi.models.loaders import CheckpointInfo
        from moshi.models.tts import DEFAULT_DSM_TTS_REPO, TTSModel

        info = CheckpointInfo.from_hf_repo(DEFAULT_DSM_TTS_REPO)
        self.model = TTSModel.from_checkpoint_info(
            info, n_q=32, temp=0.6, device=self.device
        )
        self.warm = True

    def synthesize(self, text: str, voice: str | None = None) -> bytes:
        import sphn
        import torch

        with self._lock:
            entries = self.model.prepare_script([text], padding_between=1)
            voice_path = self.model.get_voice_path(voice or self.default_voice)
            condition = self.model.make_condition_attributes([voice_path], cfg_coef=2.0)
            result = self.model.generate([entries], [condition])
            with self.model.mimi.streaming(1), torch.no_grad():
                import numpy as np

                frames = result.frames[self.model.delay_steps :]
                pcms = [
                    np.clip(
                        self.model.mimi.decode(frame[:, 1:, :]).cpu().numpy()[0, 0],
                        -1,
                        1,
                    )
                    for frame in frames
                ]
                pcm = np.concatenate(pcms, axis=-1)
            with tempfile.NamedTemporaryFile(suffix=".wav") as handle:
                sphn.write_wav(handle.name, pcm, self.model.mimi.sample_rate)
                return Path(handle.name).read_bytes()


class VoiceEngine:
    """One process, one GPU: both models loaded once and serialized by locks."""

    def __init__(self, role: str = "both", device: str = "cuda") -> None:
        self.role = role
        self.device = device
        self.stt: SttEngine | None = None
        self.tts: TtsEngine | None = None
        self.warm = False
        self.error: str | None = None

    def load(self) -> None:
        try:
            if self.role in ("both", "stt"):
                self.stt = SttEngine(self.device)
                self.stt.load()
            if self.role in ("both", "tts"):
                self.tts = TtsEngine(self.device)
                self.tts.load()
            if self.device == "cuda":
                import torch

                self.gpu_name = torch.cuda.get_device_name(0)
                self.gpu_vram_gb = round(
                    torch.cuda.get_device_properties(0).total_memory / 1024**3, 1
                )
            self.warm = True
        except Exception as exc:  # surfaced by /health for Qovery logs
            self.error = f"{type(exc).__name__}: {exc}"
            raise

    def health(self) -> dict:
        return {
            "status": "ok" if self.warm else "loading",
            "warm": self.warm,
            "role": self.role,
            "device": self.device,
            "gpu": getattr(self, "gpu_name", None),
            "vram_gb": getattr(self, "gpu_vram_gb", None),
            "stt": "kyutai/stt-1b-en_fr" if self.stt else None,
            "tts": "kyutai/tts-1.6b-en_fr" if self.tts else None,
            "stt_warm": bool(getattr(self.stt, "warm", False)),
            "tts_warm": bool(getattr(self.tts, "warm", False)),
            "error": self.error,
        }
