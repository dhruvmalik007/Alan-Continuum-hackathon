export interface VoiceConfig {
  apiUrl: string;
  token: string;
  ready: boolean;
}

export interface VoiceAction {
  action: string;
  recipient_role: 'family_member' | 'caregiver';
  recipient: string;
  status: string;
}

export interface VoiceTurn {
  reply: string;
  model: string;
  accepted: boolean;
  utterance_id: string;
  language: 'en' | 'fr';
  route: string;
  reply_source: 'fixed_rule' | 'template' | 'model';
  conversation: {
    state: 'idle' | 'awaiting_clarification';
    clarification_pending: boolean;
    clarification_kind: 'recipient' | 'confirm' | null;
  };
  actions: VoiceAction[];
  duplicate: boolean;
  speech: { renderer: 'text_only'; verbatim: boolean };
}

export interface VoiceHealth {
  configured: boolean;
  model: string;
  turn_engine: boolean;
  model_mode: 'hosted' | 'offline';
  dispatch: string;
}

export class VoiceError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = 'VoiceError';
  }
}

export function voiceConfig(): VoiceConfig {
  const apiUrl = (process.env.EXPO_PUBLIC_API_URL ?? '').replace(/\/+$/, '');
  const token = (process.env.EXPO_PUBLIC_VOICE_DEMO_TOKEN ?? '').trim();
  return { apiUrl, token, ready: apiUrl.length > 0 && token.length > 0 };
}

export function voiceReady(): boolean {
  return voiceConfig().ready;
}

export function newUtteranceId(): string {
  return `call-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function messageFrom(body: Record<string, unknown>, status: number): string {
  const detail = body.detail ?? body.reason ?? body.error;
  if (typeof detail === 'string' && detail.length > 0) return detail;
  if (status === 503) return 'Le service vocal n’est pas configuré sur le serveur.';
  return `HTTP ${status}`;
}

export async function sendVoiceTurn(
  message: string,
  utteranceId: string = newUtteranceId(),
): Promise<VoiceTurn> {
  const { apiUrl, token, ready } = voiceConfig();
  if (!ready) {
    throw new VoiceError(
      0,
      'Le service vocal n’est pas configuré : EXPO_PUBLIC_API_URL et EXPO_PUBLIC_VOICE_DEMO_TOKEN sont requis.',
    );
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 45_000);
  try {
    const response = await fetch(`${apiUrl}/v1/ai/chat`, {
      method: 'POST',
      headers: {
        accept: 'application/json',
        'content-type': 'application/json',
        authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ message, utterance_id: utteranceId }),
      signal: controller.signal,
    });

    const text = await response.text();
    let body: Record<string, unknown> = {};
    if (text) {
      try {
        body = JSON.parse(text) as Record<string, unknown>;
      } catch {
        body = {};
      }
    }

    if (!response.ok) {
      throw new VoiceError(response.status, messageFrom(body, response.status));
    }
    return body as unknown as VoiceTurn;
  } catch (error) {
    if (error instanceof VoiceError) throw error;
    if (error instanceof Error && error.name === 'AbortError') {
      throw new VoiceError(0, 'Léa met trop de temps à répondre.');
    }
    throw new VoiceError(0, 'Pas de connexion au service vocal. Vérifiez que le backend tourne.');
  } finally {
    clearTimeout(timer);
  }
}

export async function fetchVoiceHealth(): Promise<VoiceHealth | null> {
  const { apiUrl } = voiceConfig();
  if (!apiUrl) return null;
  try {
    const response = await fetch(`${apiUrl}/v1/ai/health`, {
      headers: { accept: 'application/json' },
    });
    if (!response.ok) return null;
    return (await response.json()) as VoiceHealth;
  } catch {
    return null;
  }
}

export function voiceGpuUrl(): string {
  return (process.env.EXPO_PUBLIC_VOICE_URL ?? '').replace(/\/+$/, '');
}

export function gpuVoiceReady(): boolean {
  return voiceGpuUrl().length > 0;
}

export interface GpuHealth {
  status: string;
  warm: boolean;
  stt_warm: boolean;
  tts_warm: boolean;
  stt?: string | null;
  tts?: string | null;
}

export async function fetchGpuHealth(): Promise<GpuHealth | null> {
  const url = voiceGpuUrl();
  if (!url) return null;
  try {
    const response = await fetch(`${url}/health`, { headers: { accept: 'application/json' } });
    if (!response.ok) return null;
    return (await response.json()) as GpuHealth;
  } catch {
    return null;
  }
}

export async function transcribeWav(wav: Blob, language: 'en' | 'fr' = 'fr'): Promise<string> {
  const url = voiceGpuUrl();
  if (!url) throw new VoiceError(0, 'Le moteur Moshi n’est pas configuré (EXPO_PUBLIC_VOICE_URL).');
  const form = new FormData();
  form.append('audio', wav, 'turn.wav');
  form.append('language', language);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 60_000);
  try {
    const response = await fetch(`${url}/transcribe`, { method: 'POST', body: form, signal: controller.signal });
    const raw = await response.text();
    let body: Record<string, unknown> = {};
    if (raw) {
      try {
        body = JSON.parse(raw) as Record<string, unknown>;
      } catch {
        body = {};
      }
    }
    if (!response.ok) {
      const detail = typeof body.detail === 'string' ? body.detail : 'Transcription Moshi impossible.';
      throw new VoiceError(response.status, detail);
    }
    return String(body.text ?? '').trim();
  } catch (error) {
    if (error instanceof VoiceError) throw error;
    if (error instanceof Error && error.name === 'AbortError') {
      throw new VoiceError(0, 'La transcription Moshi a expiré.');
    }
    throw new VoiceError(0, 'Le moteur Moshi est injoignable.');
  } finally {
    clearTimeout(timer);
  }
}

export async function synthesizeSpeech(text: string, voice?: string): Promise<Blob> {
  const url = voiceGpuUrl();
  if (!url) throw new VoiceError(0, 'Le moteur Moshi n’est pas configuré (EXPO_PUBLIC_VOICE_URL).');
  const response = await fetch(`${url}/synthesize`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ text, voice }),
  });
  if (!response.ok) {
    let detail = 'Synthèse Moshi impossible.';
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === 'string') detail = body.detail;
    } catch {
      // keep the default
    }
    throw new VoiceError(response.status, detail);
  }
  return await response.blob();
}
