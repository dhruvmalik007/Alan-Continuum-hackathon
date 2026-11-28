import { afterEach, describe, expect, it, vi } from 'vitest';

vi.mock('./session', () => ({
  getDevToken: vi.fn(async () => null),
  setDevToken: vi.fn(async () => undefined),
}));

import {
  DEMO_MODE,
  checkMember,
  createPairing,
  friendlyError,
  sendVoiceTurn,
  ApiError,
} from './api';
import { memberRef } from './member';

describe('demo mode contract', () => {
  it('is on when no API URL is configured', () => {
    expect(DEMO_MODE).toBe(true);
  });

  it('accepts the member without a server call', async () => {
    await expect(checkMember(memberRef('Jeanne', '1942'))).resolves.toBeUndefined();
  });

  it('returns a deterministic, copyable pairing code', async () => {
    const pairing = await createPairing(memberRef('Jeanne', '1942'), 'Jeanne');

    expect(pairing.code).toBe('ALAN-7E03');
    expect(pairing.deepLink).toBe(
      'https://t.me/alan_continuum_bot?start=ALAN-7E03',
    );
    expect(pairing.detail).toContain('Mode démo');
  });

  it('never hides an ApiError behind a generic message', () => {
    expect(friendlyError(new ApiError(422, 'Document illisible.'))).toBe(
      'Document illisible.',
    );
  });
});

describe('voice turn', () => {
  const ref = memberRef('Jeanne', '1942');
  const wav = new Uint8Array(new ArrayBuffer(48));
  const spoken = {
    heard: 'Could my daughter call me?',
    turn: {
      reply: 'I sent your daughter a request to call you.',
      language: 'en',
      route: 'callback_request',
    },
    audio: { media_type: 'audio/wav', base64: 'UklGRg==' },
  };

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
    vi.resetModules();
  });

  /** The module reads its API URL when it loads, so a configured app is a fresh import. */
  async function configuredApi(reply: unknown, status = 200) {
    vi.stubEnv('EXPO_PUBLIC_API_URL', 'https://api.example.test/');
    vi.resetModules();
    const calls: { url: string; init: RequestInit }[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init: RequestInit) => {
        calls.push({ url, init });
        if (url.endsWith('/v1/auth/dev')) {
          return new Response(JSON.stringify({ token: 'dev-token' }), { status: 200 });
        }
        return new Response(JSON.stringify(reply), { status });
      }),
    );
    return { api: await import('./api'), calls };
  }

  it('needs the server: demo mode refuses without touching the network', async () => {
    const network = vi.fn();
    vi.stubGlobal('fetch', network);

    await expect(sendVoiceTurn(ref, wav)).rejects.toMatchObject({ status: 503 });
    expect(network).not.toHaveBeenCalled();
  });

  it('posts the recording as audio/wav under the member session and returns what to play', async () => {
    const { api, calls } = await configuredApi(spoken);

    const turn = await api.sendVoiceTurn(ref, wav);

    const sent = calls[calls.length - 1];
    expect(sent.url).toBe('https://api.example.test/v1/voice/turn');
    expect(sent.init.method).toBe('POST');
    expect(sent.init.headers).toMatchObject({
      authorization: 'Bearer dev-token',
      'content-type': 'audio/wav',
    });
    expect(sent.init.body).toBe(wav);
    expect(turn).toEqual({
      heard: 'Could my daughter call me?',
      reply: 'I sent your daughter a request to call you.',
      language: 'en',
      route: 'callback_request',
      audioUri: 'data:audio/wav;base64,UklGRg==',
    });
  });

  it('keeps the reply when the server could not speak it', async () => {
    const { api } = await configuredApi({ ...spoken, audio: null });

    const turn = await api.sendVoiceTurn(ref, wav);

    expect(turn.reply).toBe('I sent your daughter a request to call you.');
    expect(turn.audioUri).toBeNull();
  });

  it('refuses a reply that has no words to say', async () => {
    const { api } = await configuredApi({ ...spoken, turn: { ...spoken.turn, reply: ' ' } });

    await expect(api.sendVoiceTurn(ref, wav)).rejects.toMatchObject({ status: 502 });
  });

  it('passes on the reason when the server cannot answer', async () => {
    const { api } = await configuredApi(
      { detail: 'Service vocal momentanément indisponible.', reason: 'speech_unavailable' },
      503,
    );

    await expect(api.sendVoiceTurn(ref, wav)).rejects.toMatchObject({
      status: 503,
      message: 'Service vocal momentanément indisponible.',
    });
  });
});
