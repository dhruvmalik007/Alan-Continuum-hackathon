import { RecorderError, type Recorder } from '@/stores/call';

import { encodeWav, mixToMono } from './wav';

/**
 * The browser's microphone, as WAV. Browsers record webm or mp4, which the speech
 * worker does not read, so a finished recording is decoded here and re-written as
 * WAV at the rate the browser decoded it: the worker resamples by itself.
 */
export function createRecorder(): Recorder | null {
  const media = globalThis.navigator?.mediaDevices;
  if (
    !media?.getUserMedia ||
    typeof MediaRecorder === 'undefined' ||
    typeof AudioContext === 'undefined'
  ) {
    return null;
  }

  let stream: MediaStream | null = null;
  let active: MediaRecorder | null = null;
  let chunks: Blob[] = [];

  // Stopping the tracks is what turns the browser's recording indicator off.
  const release = () => {
    stream?.getTracks().forEach((track) => track.stop());
    stream = null;
    active = null;
  };

  return {
    async start() {
      try {
        stream = await media.getUserMedia({
          audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
        });
      } catch {
        throw new RecorderError('denied');
      }
      chunks = [];
      active = new MediaRecorder(stream);
      active.ondataavailable = (event) => {
        if (event.data.size > 0) chunks.push(event.data);
      };
      active.start();
    },

    async stop() {
      const recording = active;
      if (!recording) return encodeWav(new Float32Array(0), 16_000);

      await new Promise<void>((resolve) => {
        recording.onstop = () => resolve();
        recording.stop();
      });
      const blob = new Blob(chunks, { type: recording.mimeType });
      release();

      const context = new AudioContext();
      try {
        const decoded = await context.decodeAudioData(await blob.arrayBuffer());
        const channels = Array.from({ length: decoded.numberOfChannels }, (_, index) =>
          decoded.getChannelData(index),
        );
        return encodeWav(mixToMono(channels), decoded.sampleRate);
      } catch {
        // A tap too short to hold any sound gives a file the browser cannot decode.
        throw new RecorderError('empty');
      } finally {
        void context.close();
      }
    },

    cancel() {
      if (active && active.state !== 'inactive') {
        active.onstop = null;
        active.stop();
      }
      release();
    },
  };
}
