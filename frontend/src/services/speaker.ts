import type { Speaker } from '@/stores/call';

/** Native builds: silent for now. The call screen is not offered there yet. */
export function createSpeaker(): Speaker {
  return {
    say: async () => {},
    stop: () => {},
  };
}
