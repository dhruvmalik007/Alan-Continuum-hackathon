import { describe, expect, it } from 'vitest';

import { encodeWav, mixToMono } from './wav';

const text = (bytes: Uint8Array, at: number, length: number): string =>
  String.fromCharCode(...bytes.slice(at, at + length));

describe('encodeWav', () => {
  it('writes the 16-bit mono PCM header the speech worker reads', () => {
    const wav = encodeWav(new Float32Array(4), 48_000);
    const view = new DataView(wav.buffer);

    expect(text(wav, 0, 4)).toBe('RIFF');
    expect(view.getUint32(4, true)).toBe(36 + 8);
    expect(text(wav, 8, 4)).toBe('WAVE');
    expect(text(wav, 12, 4)).toBe('fmt ');
    expect(view.getUint32(16, true)).toBe(16);
    expect(view.getUint16(20, true)).toBe(1); // PCM
    expect(view.getUint16(22, true)).toBe(1); // one channel
    expect(view.getUint32(24, true)).toBe(48_000);
    expect(view.getUint32(28, true)).toBe(96_000); // bytes per second
    expect(view.getUint16(32, true)).toBe(2); // bytes per sample
    expect(view.getUint16(34, true)).toBe(16);
    expect(text(wav, 36, 4)).toBe('data');
    expect(view.getUint32(40, true)).toBe(8);
    expect(wav.length).toBe(44 + 8);
  });

  it('scales samples to 16 bits and clips what is out of range', () => {
    const wav = encodeWav(new Float32Array([0, 0.5, 1, -1, 2, -2]), 16_000);
    const view = new DataView(wav.buffer);
    const samples = [0, 1, 2, 3, 4, 5].map((i) => view.getInt16(44 + 2 * i, true));

    expect(samples).toEqual([0, 16384, 32767, -32768, 32767, -32768]);
  });
});

describe('mixToMono', () => {
  it('averages the channels sample by sample', () => {
    const mono = mixToMono([new Float32Array([1, 0, -1]), new Float32Array([0, 0.5, -1])]);

    expect(Array.from(mono)).toEqual([0.5, 0.25, -1]);
  });

  it('keeps a single channel as it is', () => {
    const only = new Float32Array([0.25, -0.5]);

    expect(mixToMono([only])).toBe(only);
  });

  it('gives silence of no length when there is no channel', () => {
    expect(mixToMono([]).length).toBe(0);
  });
});
