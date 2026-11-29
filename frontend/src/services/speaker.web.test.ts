import { afterEach, describe, expect, it, vi } from 'vitest';

import { createSpeaker as createNativeSpeaker } from './speaker';
import { createSpeaker } from './speaker.web';

const reply = {
  reply: 'I sent your daughter a request to call you.',
  language: 'en' as const,
  audioUri: 'data:audio/wav;base64,UklGRg==' as string | null,
};

class FakeAudio {
  static made: FakeAudio[] = [];
  static playable = true;
  paused = false;
  onended: (() => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(readonly src: string) {
    FakeAudio.made.push(this);
  }

  async play() {
    if (!FakeAudio.playable) throw new Error('NotSupportedError');
  }

  pause() {
    this.paused = true;
  }
}

class FakeUtterance {
  lang = '';
  onend: (() => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(readonly text: string) {}
}

function browser() {
  const spoken: FakeUtterance[] = [];
  const synthesis = { speak: vi.fn((u: FakeUtterance) => spoken.push(u)), cancel: vi.fn() };
  vi.stubGlobal('Audio', FakeAudio);
  vi.stubGlobal('speechSynthesis', synthesis);
  vi.stubGlobal('SpeechSynthesisUtterance', FakeUtterance);
  return { spoken, synthesis };
}

const settle = () => new Promise<void>((resolve) => setImmediate(resolve));

afterEach(() => {
  vi.unstubAllGlobals();
  FakeAudio.made = [];
  FakeAudio.playable = true;
});

describe('browser speaker', () => {
  it('plays the audio the server sent and is done when it ends', async () => {
    const { synthesis } = browser();
    let done = false;

    void createSpeaker()
      .say(reply)
      .then(() => {
        done = true;
      });
    await settle();

    expect(FakeAudio.made[0].src).toBe(reply.audioUri);
    expect(done).toBe(false);

    FakeAudio.made[0].onended?.();
    await settle();

    expect(done).toBe(true);
    expect(synthesis.speak).not.toHaveBeenCalled();
  });

  it('reads the reply itself, in its language, when the server sent no audio', async () => {
    const { spoken } = browser();

    const saying = createSpeaker().say({ ...reply, language: 'fr', audioUri: null });
    await settle();

    expect(spoken[0].text).toBe(reply.reply);
    expect(spoken[0].lang).toBe('fr-FR');

    spoken[0].onend?.();
    await expect(saying).resolves.toBeUndefined();
  });

  it('reads the reply itself when the audio cannot be played', async () => {
    const { spoken } = browser();
    FakeAudio.playable = false;

    const saying = createSpeaker().say(reply);
    await settle();

    expect(spoken[0].text).toBe(reply.reply);
    expect(spoken[0].lang).toBe('en-GB');

    spoken[0].onend?.();
    await expect(saying).resolves.toBeUndefined();
  });

  it('falls silent at once when stopped, and the reply counts as said', async () => {
    const { synthesis } = browser();
    const speaker = createSpeaker();

    const saying = speaker.say(reply);
    await settle();
    speaker.stop();

    await expect(saying).resolves.toBeUndefined();
    expect(FakeAudio.made[0].paused).toBe(true);
    expect(synthesis.cancel).toHaveBeenCalled();
  });

  it('stays silent without failing where the browser cannot speak', async () => {
    await expect(createSpeaker().say({ ...reply, audioUri: null })).resolves.toBeUndefined();
  });
});

describe('native speaker', () => {
  it('says nothing yet and does not fail', async () => {
    const speaker = createNativeSpeaker();

    await expect(speaker.say(reply)).resolves.toBeUndefined();
    expect(() => speaker.stop()).not.toThrow();
  });
});
