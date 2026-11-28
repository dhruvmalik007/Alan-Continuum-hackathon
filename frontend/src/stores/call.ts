import { createStore } from 'zustand/vanilla';

import type { VoiceTurn } from '@/services/api';

/**
 * One call with Léa, a turn at a time: the patient taps, speaks, taps again; the
 * recording goes to the server; the reply is shown and said. The app decides
 * nothing here. Tap to start and tap to finish, not press-and-hold: holding a
 * button while speaking is hard for many older patients.
 */

export type CallStatus = 'idle' | 'recording' | 'sending' | 'speaking';

export class RecorderError extends Error {
  constructor(readonly reason: 'denied' | 'unavailable' | 'empty') {
    super(reason);
    this.name = 'RecorderError';
  }
}

export interface Recorder {
  start(): Promise<void>;
  /** The finished recording, as a WAV file. */
  stop(): Promise<Uint8Array<ArrayBuffer>>;
  cancel(): void;
}

export interface Speaker {
  /** Resolves when the reply has been said, or was stopped. */
  say(turn: Pick<VoiceTurn, 'reply' | 'language' | 'audioUri'>): Promise<void>;
  stop(): void;
}

export const CALL_COPY = {
  emergency: 'En cas d’urgence, appelez le 15 ou le 112.',
  unsupported: 'L’appel vocal n’est pas encore disponible sur cet appareil.',
  denied:
    'Le micro n’est pas autorisé. Autorisez-le dans les réglages de votre navigateur, puis réessayez.',
  nothingHeard:
    'Je n’ai rien entendu. Appuyez sur le bouton, parlez, puis appuyez de nouveau.',
  failed: 'Je n’ai pas pu vous répondre. Réessayez dans un instant.',
} as const;

// A WAV file with no sound in it is only its header.
const WAV_HEADER_BYTES = 44;
// The server takes one utterance of 60 s at most; this leaves a margin.
const MAX_RECORDING_MS = 45_000;

export interface CallState {
  status: CallStatus;
  /** False where this device cannot record: the screen says so instead of a button. */
  supported: boolean;
  heard: string | null;
  reply: string | null;
  error: string | null;
  toggle: () => Promise<void>;
  hangUp: () => void;
}

interface CallDeps {
  recorder: Recorder | null;
  speaker: Speaker;
  send: (wav: Uint8Array<ArrayBuffer>) => Promise<VoiceTurn>;
  maxRecordingMs?: number;
}

export function createCallStore({
  recorder,
  speaker,
  send,
  maxRecordingMs = MAX_RECORDING_MS,
}: CallDeps) {
  // Each recording is one turn. Whatever comes back for an older turn (the patient
  // hung up, or already started speaking again) is dropped.
  let turnId = 0;
  let opening = false;
  let limit: ReturnType<typeof setTimeout> | null = null;

  const clearLimit = () => {
    if (limit !== null) clearTimeout(limit);
    limit = null;
  };

  return createStore<CallState>()((set, get) => {
    const listen = async (mic: Recorder) => {
      speaker.stop();
      turnId += 1;
      const mine = turnId;
      opening = true;
      set({ status: 'recording', error: null });
      try {
        await mic.start();
      } catch (error) {
        if (mine === turnId) {
          const denied = error instanceof RecorderError && error.reason === 'denied';
          set({ status: 'idle', error: denied ? CALL_COPY.denied : CALL_COPY.unsupported });
        }
        return;
      } finally {
        opening = false;
      }
      if (mine !== turnId) {
        mic.cancel();
        return;
      }
      limit = setTimeout(() => void get().toggle(), maxRecordingMs);
    };

    const answer = async (mic: Recorder) => {
      clearLimit();
      const mine = turnId;
      set({ status: 'sending' });

      let turn: VoiceTurn;
      try {
        const wav = await mic.stop();
        if (wav.length <= WAV_HEADER_BYTES) throw new RecorderError('empty');
        turn = await send(wav);
      } catch (error) {
        if (mine !== turnId) return;
        const reason =
          error instanceof RecorderError
            ? CALL_COPY.nothingHeard
            : `${error instanceof Error && error.message ? error.message : CALL_COPY.failed} ${CALL_COPY.emergency}`;
        set({ status: 'idle', error: reason });
        return;
      }
      if (mine !== turnId) return;

      set({ status: 'speaking', heard: turn.heard, reply: turn.reply, error: null });
      try {
        await speaker.say(turn);
      } catch {
        // The words are on the screen even when they could not be said.
      }
      if (mine === turnId) set({ status: 'idle' });
    };

    return {
      status: 'idle',
      supported: recorder !== null,
      heard: null,
      reply: null,
      error: null,

      async toggle() {
        if (!recorder) {
          set({ error: CALL_COPY.unsupported });
          return;
        }
        const { status } = get();
        if (status === 'sending' || opening) return;
        if (status === 'recording') {
          await answer(recorder);
          return;
        }
        await listen(recorder);
      },

      hangUp() {
        turnId += 1;
        clearLimit();
        recorder?.cancel();
        speaker.stop();
        set({ status: 'idle' });
      },
    };
  });
}
