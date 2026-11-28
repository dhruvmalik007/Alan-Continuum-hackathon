import { afterEach, describe, expect, it, vi } from 'vitest';

import { RecorderError } from '@/stores/call';

import { createRecorder as createNativeRecorder } from './recorder';
import { createRecorder } from './recorder.web';

class FakeTrack {
  stopped = false;

  stop() {
    this.stopped = true;
  }
}

class FakeStream {
  tracks = [new FakeTrack()];

  getTracks() {
    return this.tracks;
  }
}

class FakeMediaRecorder {
  state: 'inactive' | 'recording' = 'inactive';
  mimeType = 'audio/webm';
  ondataavailable: ((event: { data: Blob }) => void) | null = null;
  onstop: (() => void) | null = null;

  start() {
    this.state = 'recording';
  }

  stop() {
    this.state = 'inactive';
    this.ondataavailable?.({ data: new Blob(['sound']) });
    this.onstop?.();
  }
}

interface Decoded {
  numberOfChannels: number;
  sampleRate: number;
  getChannelData(index: number): Float32Array;
}

let decode: () => Promise<Decoded>;
let contextsClosed = 0;

class FakeAudioContext {
  decodeAudioData() {
    return decode();
  }

  async close() {
    contextsClosed += 1;
  }
}

function browser(getUserMedia: (constraints: unknown) => Promise<FakeStream>) {
  vi.stubGlobal('navigator', { mediaDevices: { getUserMedia } });
  vi.stubGlobal('MediaRecorder', FakeMediaRecorder);
  vi.stubGlobal('AudioContext', FakeAudioContext);
}

const stereo = (): Decoded => ({
  numberOfChannels: 2,
  sampleRate: 48_000,
  getChannelData: (index) => new Float32Array(index === 0 ? [1, 1, 1] : [0, 0, 0]),
});

afterEach(() => {
  vi.unstubAllGlobals();
  contextsClosed = 0;
});

describe('browser recorder', () => {
  it('is not offered where the browser cannot record', () => {
    vi.stubGlobal('navigator', {});

    expect(createRecorder()).toBeNull();
  });

  it('returns the recording as one-channel WAV at the rate the browser decoded', async () => {
    const stream = new FakeStream();
    const asked = vi.fn(async () => stream);
    browser(asked);
    decode = async () => stereo();

    const recorder = createRecorder();
    await recorder?.start();
    const wav = await recorder?.stop();

    expect(asked).toHaveBeenCalledWith({ audio: expect.anything() });
    const view = new DataView(wav!.buffer);
    expect(view.getUint16(22, true)).toBe(1);
    expect(view.getUint32(24, true)).toBe(48_000);
    expect(wav!.length).toBe(44 + 3 * 2);
    // Half of full scale: the two channels were averaged.
    expect(view.getInt16(44, true)).toBe(16384);
    // The microphone light goes off as soon as the patient has finished.
    expect(stream.tracks[0].stopped).toBe(true);
    expect(contextsClosed).toBe(1);
  });

  it('reports a refused microphone', async () => {
    browser(async () => {
      throw new Error('NotAllowedError');
    });

    await expect(createRecorder()?.start()).rejects.toMatchObject({ reason: 'denied' });
  });

  it('releases the microphone when the call is cancelled', async () => {
    const stream = new FakeStream();
    browser(async () => stream);

    const recorder = createRecorder();
    await recorder?.start();
    recorder?.cancel();

    expect(stream.tracks[0].stopped).toBe(true);
  });

  it('returns no sound when nothing was being recorded', async () => {
    browser(async () => new FakeStream());

    const wav = await createRecorder()?.stop();

    expect(wav?.length).toBe(44);
  });

  it('counts a recording the browser cannot decode as no sound', async () => {
    browser(async () => new FakeStream());
    decode = async () => {
      throw new Error('EncodingError');
    };

    const recorder = createRecorder();
    await recorder?.start();

    await expect(recorder?.stop()).rejects.toBeInstanceOf(RecorderError);
    expect(contextsClosed).toBe(1);
  });
});

describe('native recorder', () => {
  it('is not offered yet: the screen says so instead of showing a dead button', () => {
    expect(createNativeRecorder()).toBeNull();
  });
});
