import { afterEach, describe, expect, it, vi } from 'vitest';

import type { VoiceTurn } from '@/services/api';

import {
  CALL_COPY,
  RecorderError,
  createCallStore,
  type Recorder,
  type Speaker,
} from './call';

const turn: VoiceTurn = {
  heard: 'Could my daughter call me?',
  reply: 'I sent your daughter a request to call you.',
  language: 'en',
  route: 'callback_request',
  audioUri: 'data:audio/wav;base64,UklGRg==',
};

/** A promise the test settles when it chooses. */
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

const settle = () => new Promise<void>((resolve) => setImmediate(resolve));

class FakeRecorder implements Recorder {
  started = 0;
  stopped = 0;
  cancelled = 0;
  startError: Error | null = null;
  opening: Promise<void> | null = null;
  wav = new Uint8Array(new ArrayBuffer(44 + 320));

  async start() {
    if (this.opening) await this.opening;
    if (this.startError) throw this.startError;
    this.started += 1;
  }

  async stop() {
    this.stopped += 1;
    return this.wav;
  }

  cancel() {
    this.cancelled += 1;
  }
}

class FakeSpeaker implements Speaker {
  said: string[] = [];
  stopped = 0;
  private finish: (() => void) | null = null;

  say(spoken: Pick<VoiceTurn, 'reply' | 'language' | 'audioUri'>) {
    this.said.push(spoken.reply);
    return new Promise<void>((resolve) => {
      this.finish = resolve;
    });
  }

  stop() {
    this.stopped += 1;
    this.done();
  }

  done() {
    this.finish?.();
    this.finish = null;
  }
}

function call(send: (wav: Uint8Array<ArrayBuffer>) => Promise<VoiceTurn> = async () => turn) {
  const recorder = new FakeRecorder();
  const speaker = new FakeSpeaker();
  const sent = vi.fn(send);
  const store = createCallStore({ recorder, speaker, send: sent, maxRecordingMs: 45_000 });
  return { store, recorder, speaker, sent, state: () => store.getState() };
}

afterEach(() => {
  vi.useRealTimers();
});

describe('one turn of the call', () => {
  it('opens the microphone on the first tap', async () => {
    const { state, recorder } = call();

    await state().toggle();

    expect(state().status).toBe('recording');
    expect(recorder.started).toBe(1);
  });

  it('sends the recording on the second tap, then shows and says the reply', async () => {
    const { state, recorder, speaker, sent } = call();

    await state().toggle();
    void state().toggle();
    await settle();

    expect(sent).toHaveBeenCalledWith(recorder.wav);
    expect(state()).toMatchObject({
      status: 'speaking',
      heard: 'Could my daughter call me?',
      reply: 'I sent your daughter a request to call you.',
      error: null,
    });
    expect(speaker.said).toEqual(['I sent your daughter a request to call you.']);

    speaker.done();
    await settle();

    expect(state().status).toBe('idle');
    expect(state().reply).toBe('I sent your daughter a request to call you.');
  });

  it('does nothing on a tap while the reply is on its way', async () => {
    const pending = deferred<VoiceTurn>();
    const { state, recorder } = call(() => pending.promise);

    await state().toggle();
    void state().toggle();
    await settle();
    await state().toggle();

    expect(state().status).toBe('sending');
    expect(recorder.started).toBe(1);
  });

  it('cuts the reply off and listens again when tapped while it is spoken', async () => {
    const { state, recorder, speaker } = call();

    await state().toggle();
    void state().toggle();
    await settle();
    await state().toggle();

    expect(speaker.stopped).toBeGreaterThan(0);
    expect(state().status).toBe('recording');
    expect(recorder.started).toBe(2);
  });

  it('ignores a second tap while the microphone is still opening', async () => {
    const opening = deferred<void>();
    const { state, recorder } = call();
    recorder.opening = opening.promise;

    void state().toggle();
    await state().toggle();

    expect(recorder.stopped).toBe(0);
    expect(state().status).toBe('recording');
  });

  it('sends by itself a recording that runs too long', async () => {
    vi.useFakeTimers();
    const { state, sent } = call();

    await state().toggle();
    await vi.advanceTimersByTimeAsync(45_000);

    expect(sent).toHaveBeenCalledTimes(1);
  });
});

describe('when a turn cannot complete', () => {
  it('explains a refused microphone and sends nothing', async () => {
    const { state, recorder, sent } = call();
    recorder.startError = new RecorderError('denied');

    await state().toggle();

    expect(state()).toMatchObject({ status: 'idle', error: CALL_COPY.denied });
    expect(sent).not.toHaveBeenCalled();
  });

  it('does not send a recording with no sound in it', async () => {
    const { state, recorder, sent } = call();
    recorder.wav = new Uint8Array(new ArrayBuffer(44));

    await state().toggle();
    await state().toggle();

    expect(sent).not.toHaveBeenCalled();
    expect(state()).toMatchObject({ status: 'idle', error: CALL_COPY.nothingHeard });
  });

  it('says why a turn failed, gives the emergency number and plays nothing', async () => {
    const { state, speaker } = call(async () => {
      throw new Error('Service vocal momentanément indisponible.');
    });

    await state().toggle();
    await state().toggle();

    expect(state().status).toBe('idle');
    expect(state().error).toContain('Service vocal momentanément indisponible.');
    expect(state().error).toContain(CALL_COPY.emergency);
    expect(speaker.said).toEqual([]);
  });

  it('drops a reply that arrives after the patient hung up', async () => {
    const pending = deferred<VoiceTurn>();
    const { state, recorder, speaker } = call(() => pending.promise);

    await state().toggle();
    void state().toggle();
    await settle();
    state().hangUp();
    pending.resolve(turn);
    await settle();

    expect(state()).toMatchObject({ status: 'idle', reply: null });
    expect(speaker.said).toEqual([]);
    expect(recorder.cancelled).toBe(1);
  });

  it('says so on a device that cannot record', async () => {
    const speaker = new FakeSpeaker();
    const store = createCallStore({ recorder: null, speaker, send: async () => turn });

    expect(store.getState().supported).toBe(false);
    await store.getState().toggle();

    expect(store.getState()).toMatchObject({ status: 'idle', error: CALL_COPY.unsupported });
  });
});
