/**
 * The speech worker reads WAV. Browsers record webm or mp4, so a recording is
 * decoded on the device and re-written here as 16-bit mono PCM before it is sent.
 */

const HEADER_BYTES = 44;
const BYTES_PER_SAMPLE = 2;

function writeText(view: DataView, at: number, text: string): void {
  for (let i = 0; i < text.length; i += 1) {
    view.setUint8(at + i, text.charCodeAt(i));
  }
}

/** Samples in [-1, 1] to a complete WAV file: 16-bit PCM, one channel. */
export function encodeWav(samples: Float32Array, sampleRate: number): Uint8Array<ArrayBuffer> {
  const dataBytes = samples.length * BYTES_PER_SAMPLE;
  const buffer = new ArrayBuffer(HEADER_BYTES + dataBytes);
  const view = new DataView(buffer);

  writeText(view, 0, 'RIFF');
  view.setUint32(4, 36 + dataBytes, true);
  writeText(view, 8, 'WAVE');
  writeText(view, 12, 'fmt ');
  view.setUint32(16, 16, true); // size of the format block
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // one channel
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * BYTES_PER_SAMPLE, true);
  view.setUint16(32, BYTES_PER_SAMPLE, true);
  view.setUint16(34, 16, true);
  writeText(view, 36, 'data');
  view.setUint32(40, dataBytes, true);

  for (let i = 0; i < samples.length; i += 1) {
    const clipped = Math.max(-1, Math.min(1, samples[i]));
    const scaled = clipped < 0 ? clipped * 0x8000 : clipped * 0x7fff;
    view.setInt16(HEADER_BYTES + i * BYTES_PER_SAMPLE, Math.round(scaled), true);
  }
  return new Uint8Array(buffer);
}

/** A stereo microphone to one channel: the speech worker listens to one voice. */
export function mixToMono(channels: Float32Array[]): Float32Array {
  if (channels.length === 0) return new Float32Array(0);
  if (channels.length === 1) return channels[0];

  const mono = new Float32Array(channels[0].length);
  for (let i = 0; i < mono.length; i += 1) {
    let sum = 0;
    for (const channel of channels) sum += channel[i] ?? 0;
    mono[i] = sum / channels.length;
  }
  return mono;
}
