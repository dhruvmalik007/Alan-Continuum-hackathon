import type { Speaker } from '@/stores/call';

const VOICES = { fr: 'fr-FR', en: 'en-GB' } as const;

/**
 * Says the reply in the browser: the audio the server sent when there is some,
 * otherwise the browser's own voice reading the same words. A reply is never lost
 * because it could not be played; the screen shows it either way.
 */
export function createSpeaker(): Speaker {
  let audio: HTMLAudioElement | null = null;
  let settle: (() => void) | null = null;

  const finish = () => {
    const done = settle;
    settle = null;
    done?.();
  };

  const readAloud = (text: string, language: 'fr' | 'en') => {
    const synthesis = globalThis.speechSynthesis;
    if (!synthesis || typeof SpeechSynthesisUtterance === 'undefined') {
      finish();
      return;
    }
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = VOICES[language];
    utterance.onend = finish;
    utterance.onerror = finish;
    synthesis.speak(utterance);
  };

  const silence = () => {
    audio?.pause();
    audio = null;
    globalThis.speechSynthesis?.cancel();
  };

  return {
    say({ reply, language, audioUri }) {
      silence();
      finish();
      return new Promise<void>((resolve) => {
        settle = resolve;
        if (!audioUri || typeof Audio === 'undefined') {
          readAloud(reply, language);
          return;
        }
        const player = new Audio(audioUri);
        audio = player;
        const fallBack = () => {
          if (audio !== player) return;
          audio = null;
          readAloud(reply, language);
        };
        player.onended = finish;
        player.onerror = fallBack;
        player.play().catch(fallBack);
      });
    },

    stop() {
      silence();
      finish();
    },
  };
}
