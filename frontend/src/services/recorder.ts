import type { Recorder } from '@/stores/call';

/**
 * Native builds: not recorded yet. The web build (`recorder.web.ts`) is the one
 * that is installed from the browser today. Returning null makes the call screen
 * say so instead of showing a button that does nothing.
 */
export function createRecorder(): Recorder | null {
  return null;
}
