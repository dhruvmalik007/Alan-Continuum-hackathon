interface SpeechResultLike {
  isFinal: boolean;
  0: { transcript: string };
}

interface SpeechResultListLike {
  length: number;
  [index: number]: SpeechResultLike;
}

interface SpeechResultEventLike {
  resultIndex: number;
  results: SpeechResultListLike;
}

interface SpeechErrorEventLike {
  error?: string;
}

interface RecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((event: SpeechResultEventLike) => void) | null;
  onerror: ((event: SpeechErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}

interface UtteranceLike {
  text: string;
  lang: string;
  rate: number;
  pitch: number;
  onend: (() => void) | null;
  onerror: (() => void) | null;
}

interface SpeechGlobal {
  SpeechRecognition?: new () => RecognitionLike;
  webkitSpeechRecognition?: new () => RecognitionLike;
  speechSynthesis?: { speak(utterance: UtteranceLike): void; cancel(): void };
  SpeechSynthesisUtterance?: new (text: string) => UtteranceLike;
}

export interface ListeningHandlers {
  onPartial?: (text: string) => void;
  onFinal: (text: string) => void;
  onError: (message: string) => void;
  onEnd?: () => void;
}

function speechGlobal(): SpeechGlobal | null {
  return typeof globalThis === 'undefined' ? null : (globalThis as unknown as SpeechGlobal);
}

export function canRecognize(): boolean {
  const speech = speechGlobal();
  return Boolean(speech && (speech.SpeechRecognition || speech.webkitSpeechRecognition));
}

export function canSpeak(): boolean {
  const speech = speechGlobal();
  return Boolean(speech?.speechSynthesis && speech?.SpeechSynthesisUtterance);
}

export function stopSpeaking(): void {
  speechGlobal()?.speechSynthesis?.cancel();
}

export function speak(text: string, language: 'en' | 'fr' = 'en', onEnd?: () => void): boolean {
  const speech = speechGlobal();
  if (!speech?.speechSynthesis || !speech.SpeechSynthesisUtterance) return false;
  speech.speechSynthesis.cancel();
  const utterance = new speech.SpeechSynthesisUtterance(text);
  utterance.lang = language === 'fr' ? 'fr-FR' : 'en-US';
  utterance.rate = 0.95;
  utterance.pitch = 1;
  utterance.onend = () => onEnd?.();
  utterance.onerror = () => onEnd?.();
  speech.speechSynthesis.speak(utterance);
  return true;
}

function errorMessage(code?: string): string {
  switch (code) {
    case 'not-allowed':
    case 'service-not-allowed':
      return 'Autorisez le micro dans le navigateur, puis réessayez.';
    case 'no-speech':
      return 'Je n’ai pas entendu. Parlez un peu plus fort.';
    case 'audio-capture':
      return 'Aucun micro détecté.';
    case 'network':
      return 'La reconnaissance vocale a besoin du réseau.';
    default:
      return 'La reconnaissance vocale a échoué.';
  }
}

export function listenOnce(
  handlers: ListeningHandlers,
  language: 'en' | 'fr' = 'en',
): { stop: () => void } | null {
  const speech = speechGlobal();
  const Recognition = speech?.SpeechRecognition ?? speech?.webkitSpeechRecognition;
  if (!speech || !Recognition) {
    handlers.onError('La reconnaissance vocale n’est pas disponible. Utilisez le texte.');
    return null;
  }

  const recognition = new Recognition();
  recognition.lang = language === 'fr' ? 'fr-FR' : 'en-US';
  recognition.continuous = false;
  recognition.interimResults = true;
  recognition.maxAlternatives = 1;

  let finalText = '';
  let settled = false;

  recognition.onresult = (event) => {
    let interim = '';
    for (let index = event.resultIndex; index < event.results.length; index += 1) {
      const result = event.results[index];
      const transcript = result[0]?.transcript ?? '';
      if (result.isFinal) finalText += transcript;
      else interim += transcript;
    }
    if (interim) handlers.onPartial?.(interim);
    if (finalText.trim()) {
      settled = true;
      handlers.onFinal(finalText.trim());
      recognition.stop();
    }
  };

  recognition.onerror = (event) => {
    if (event.error === 'aborted') return;
    handlers.onError(errorMessage(event.error));
  };

  recognition.onend = () => {
    if (!settled && finalText.trim()) {
      settled = true;
      handlers.onFinal(finalText.trim());
    }
    handlers.onEnd?.();
  };

  try {
    recognition.start();
  } catch {
    handlers.onError('Le micro n’a pas pu démarrer.');
    return null;
  }

  return { stop: () => recognition.stop() };
}

export interface WavRecorder {
  stop: () => Promise<Blob>;
}

function encodeWav(chunks: Float32Array[], sampleRate: number): Blob {
  const length = chunks.reduce((total, chunk) => total + chunk.length, 0);
  const buffer = new ArrayBuffer(44 + length * 2);
  const view = new DataView(buffer);
  const writeString = (offset: number, value: string) => {
    for (let index = 0; index < value.length; index += 1) {
      view.setUint8(offset + index, value.charCodeAt(index));
    }
  };
  writeString(0, 'RIFF');
  view.setUint32(4, 36 + length * 2, true);
  writeString(8, 'WAVE');
  writeString(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeString(36, 'data');
  view.setUint32(40, length * 2, true);
  let offset = 44;
  for (const chunk of chunks) {
    for (let index = 0; index < chunk.length; index += 1) {
      const sample = Math.max(-1, Math.min(1, chunk[index]));
      view.setInt16(offset, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
      offset += 2;
    }
  }
  return new Blob([view], { type: 'audio/wav' });
}

export async function recordWav(onLevel?: (level: number) => void): Promise<WavRecorder | null> {
  const nav = (globalThis as { navigator?: Navigator }).navigator;
  if (!nav?.mediaDevices?.getUserMedia) return null;
  const stream = await nav.mediaDevices.getUserMedia({ audio: true });
  const Context = (globalThis as { AudioContext?: typeof AudioContext }).AudioContext
    ?? (globalThis as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!Context) {
    stream.getTracks().forEach((track) => track.stop());
    return null;
  }
  const context = new Context();
  await context.resume();
  const source = context.createMediaStreamSource(stream);
  const processor = context.createScriptProcessor(4096, 1, 1);
  const chunks: Float32Array[] = [];
  processor.onaudioprocess = (event) => {
    const data = event.inputBuffer.getChannelData(0);
    chunks.push(new Float32Array(data));
    if (onLevel) {
      let sum = 0;
      for (let index = 0; index < data.length; index += 1) sum += data[index] * data[index];
      onLevel(Math.sqrt(sum / data.length));
    }
  };
  source.connect(processor);
  processor.connect(context.destination);
  return {
    stop: async () => {
      try {
        processor.disconnect();
        source.disconnect();
      } finally {
        stream.getTracks().forEach((track) => track.stop());
        await context.close();
      }
      return encodeWav(chunks, context.sampleRate);
    },
  };
}

export function playWav(blob: Blob, onEnd?: () => void): { stop: () => void } | null {
  const AudioConstructor = (globalThis as { Audio?: typeof Audio }).Audio;
  if (!AudioConstructor) return null;
  const url = URL.createObjectURL(blob);
  const audio = new AudioConstructor(url);
  audio.onended = () => {
    URL.revokeObjectURL(url);
    onEnd?.();
  };
  audio.onerror = () => {
    URL.revokeObjectURL(url);
    onEnd?.();
  };
  void audio.play();
  return {
    stop: () => {
      audio.pause();
      URL.revokeObjectURL(url);
    },
  };
}
