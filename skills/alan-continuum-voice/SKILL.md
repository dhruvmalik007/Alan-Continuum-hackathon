---
name: alan-continuum-voice
description: |
  The speech loop for Alan Continuum: on-device Phonon TTS, Kyutai STT on Modal, and the
  Android voice-only call screen. Use when wiring speech recognition and synthesis, deploying
  the STT service, exporting Phonon to ONNX, or debugging why the phone hears nothing. Covers
  the fr-FR ASR configuration, the ONNX three-graph split, real-time factor measurements, and
  the licence constraint on the 40M weights. Trigger phrases: Phonon, TTS, STT, ASR, Moshi,
  Kyutai, Mimi, ONNX export, voice loop, duplex, the phone hears nothing, speech.
license: MIT
---

# The voice loop

Three pieces, and the asymmetry between them is the architecture.

| piece | runs | why there |
|---|---|---|
| **Phonon 40M** (Gradium) | on the phone, ONNX Runtime | latency is *audible*; a 40M model fits |
| **kyutai/stt-1b-en_fr** | Modal GPU | the patient just stopped talking; 200 ms is invisible |
| the turn (gate → LLM) | Modal / Bedrock | needs the network anyway |

## The licence fact you must not misstate

**Phonon 40M is CC BY-NC 4.0 — non-commercial.** For a hackathon that is fine.
Shipping it inside Alan requires a commercial licence from Gradium, or a
different voice. Phonon 31M (English) is Apache 2.0.

Say this out loud in the pitch if a judge asks about production. Claiming
"we can ship this" would be false, and getting caught on a licence during a
health-tech pitch is worse than not having the feature.

## The voice-only call screen

Deliberate product decision: **no text field on the call screen.**

A text field is a fallback that quietly becomes the main path. Then the demo is
typing, not talking, and the accessibility claim collapses — the patients this
is for cannot reliably use a keyboard mid-conversation.

`VoiceLoop.submitText()` exists for the accessibility route, but the call screen
does not show it. Keep it that way.

## Starting the loop

Listening starts **when the call screen opens**, not on a second tap. The patient
already pressed "Appeler Léa"; asking them to confirm again before they can
speak is the interaction a voice-first design exists to remove.

`PlatformAsr` must be configured `fr-FR` explicitly. The default follows the
device locale, and an English recogniser on French speech returns confident
nonsense — the worst failure mode, because it does not look like a failure.

## When the phone hears nothing

In order, and each one is a real cause seen yesterday:

1. **Permission.** `adb shell dumpsys package fr.alan.patient | grep RECORD_AUDIO`.
2. **Locale.** `PlatformAsr` must set `fr-FR`; check logcat for the recogniser's
   chosen language.
3. **Physical silence.** The recogniser returns "Je n'ai pas entendu" with no
   error — that is correct behaviour in a quiet room, not a bug. **Say something
   out loud before debugging code.**
4. **No media player.** A handset with no app registered for `audio/*` cannot
   play a WAV through its own speaker, so you cannot inject test speech. Yesterday
   `/data/local/tmp` push worked but playback did not — verify with
   `adb shell cmd package query-activities -a android.intent.action.VIEW -t audio/mp4`.
   If that returns nothing, **test by speaking, not by injection.**

## Phonon ONNX: three graphs, and why not one

`generate` is data-dependent — each frame consumes the previous latent and stops
on an EOS decision. A single exported graph would need that loop traced *inside*
the graph, and both export paths fail there:

- legacy tracer: `aten::full … Argument types: … Device` (the KV cache)
- `torch.export` on the whole `generate`: stopping criteria are data-dependent

So the loop stays in Rust and three graphs are exported, each parity-checked:

| graph | parity vs torch |
|---|---|
| `phonon_step2.onnx` | 5.2e-06 |
| `phonon_flow.onnx` | 7.1e-07 |
| `phonon_codec.onnx` | 1.9e-07 |

**Four export settings, each of which cost a failed attempt:**

1. **float32.** ORT has no bf16 kernel for `Where` — a bf16 graph loads and then
   refuses to run.
2. **`use_cache=False`.** The lazy KV cache is what emits the untraceable node.
3. **`dynamo=True`.** The legacy path cannot serialise a `device` argument on
   `torch.full`. Needs `onnxscript`.
4. **`dynamic_axes` mandatory**, or the prompt length is baked in and every later
   frame fails `Got: 5 Expected: 4`.

## The measurement to quote

On a Samsung A226B (the weakest device in the fleet):

```
{"frames":50,"audio_s":4.00,"synth_ms":2942,"decode_ms":969,"rms":0.1874}
```

**RTF ≈ 0.98** — 4.00 s of speech in 3.91 s, no KV cache. That is the number
that makes on-device TTS credible, and it is measured, not estimated.

Footprint is ~226 MB fp32. Int8 on backbone + flow should land near 60 MB; keep
the codec fp16 because audio quality is perceptually sensitive there.

## EOS does not work, and that is fine

Measured: on *"Bonjour."* the EOS logit peaks at −1.9 on frame 9 (0.72 s) while
speech does not start until ~1.6 s and ends ~3.8 s. The peak is during the
lead-in, so **no threshold can delimit an utterance** — −4.0 fires before a word
is spoken, 4.0 never fires.

Utterance control is waveform-based instead: a prompt-derived cap, then
`utterance::trim`, which took *"Bonjour."* from RMS 0.0012 to 0.2621 on the host
and 0.2562 on the device. EOS stays exported as a diagnostic only.

**If you find yourself tuning an EOS threshold, stop — it is the wrong lever.**

## Demo fallback

If the room is loud or the phone refuses to hear: **pre-record the working call
and talk over it.** Rehearse the two moments that land — the phone speaking, and
the second phone buzzing — until they are boring.
