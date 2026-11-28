import type { Pairing, PatientProfile, ScreeningDecision } from '@/types';
import { profileToPayload } from '@/features/onboarding/validation';

import { demoPairingCode, telegramDeepLink } from './pairing';
import { getDevToken, setDevToken } from './session';

const RAW_API_URL = process.env.EXPO_PUBLIC_API_URL ?? '';

export const API_URL = RAW_API_URL.replace(/\/+$/, '');
export const DEMO_MODE = API_URL.length === 0 || process.env.EXPO_PUBLIC_DEMO === '1';

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly detail?: string,
  ) {
    super(detail ? `${message} — ${detail}` : message);
    this.name = 'ApiError';
  }
}

interface PairingResponse {
  code?: string;
  deep_link?: string;
  paired?: boolean;
  configured?: boolean;
  detail?: string;
}

function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' ? (value as Record<string, unknown>) : {};
}

function messageFrom(body: Record<string, unknown>, status: number): string {
  const candidate = body.detail ?? body.reason ?? body.error ?? `HTTP ${status}`;
  return typeof candidate === 'string' && candidate.length > 0 ? candidate : `HTTP ${status}`;
}

async function request<T>(
  path: string,
  options: {
    method?: 'GET' | 'POST' | 'PUT' | 'DELETE';
    body?: unknown;
    /** A recording, sent as it is instead of a JSON body. */
    audio?: Uint8Array<ArrayBuffer>;
    allow404?: boolean;
    token?: string | null;
    timeoutMs?: number;
  } = {},
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), options.timeoutMs ?? 20_000);

  try {
    const response = await fetch(`${API_URL}${path}`, {
      method: options.method ?? 'GET',
      headers: {
        accept: 'application/json',
        ...(options.body === undefined ? {} : { 'content-type': 'application/json' }),
        ...(options.audio === undefined ? {} : { 'content-type': 'audio/wav' }),
        ...(options.token ? { authorization: `Bearer ${options.token}` } : {}),
      },
      body: options.audio ?? (options.body === undefined ? undefined : JSON.stringify(options.body)),
      signal: controller.signal,
    });

    const text = await response.text();
    let body: Record<string, unknown> = {};
    if (text) {
      try {
        body = asRecord(JSON.parse(text));
      } catch {
        body = {};
      }
    }

    if (options.allow404 && response.status === 404) {
      return body as T;
    }
    if (!response.ok) {
      throw new ApiError(
        response.status,
        messageFrom(body, response.status),
        typeof body.hint === 'string' ? body.hint : undefined,
      );
    }
    return body as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error instanceof Error && error.name === 'AbortError') {
      throw new ApiError(0, 'Le serveur met trop de temps à répondre.');
    }
    throw new ApiError(0, 'Pas de connexion. Vérifiez le réseau puis réessayez.');
  } finally {
    clearTimeout(timer);
  }
}

async function ensureDevToken(ref: string): Promise<string> {
  const cached = await getDevToken(ref);
  if (cached) return cached;

  const body = await request<{ token?: string }>('/v1/auth/dev', {
    method: 'POST',
    body: { ref },
  });
  if (!body.token) {
    throw new ApiError(401, 'Session indisponible.');
  }
  await setDevToken(ref, body.token);
  return body.token;
}

/**
 * Prove the backend accepts this ref before the patient invests four screens in
 * a session that cannot save. A 404 is success: the member simply has no
 * documents yet.
 */
export async function checkMember(ref: string): Promise<void> {
  if (DEMO_MODE) return;
  const token = await ensureDevToken(ref);
  await request(`/v1/members/${encodeURIComponent(ref)}/documents`, {
    allow404: true,
    token,
  });
}

export interface ProfileSaveResult {
  data?: Record<string, unknown>;
  screening_decision?: ScreeningDecision | null;
  updated_at?: string;
}

export async function saveProfile(
  ref: string,
  profile: PatientProfile,
): Promise<ProfileSaveResult | null> {
  if (DEMO_MODE) return null;
  const token = await ensureDevToken(ref);
  return request<ProfileSaveResult>(`/v1/members/${encodeURIComponent(ref)}/profile`, {
    method: 'PUT',
    body: { data: profileToPayload(profile) },
    token,
  });
}

export async function createPairing(
  ref: string,
  displayName: string,
): Promise<Pairing> {
  if (DEMO_MODE) {
    const code = demoPairingCode(ref);
    return {
      code,
      deepLink: telegramDeepLink(code),
      paired: false,
      configured: false,
      detail: 'Mode démo : code généré sur cet appareil.',
    };
  }

  const token = await ensureDevToken(ref);
  const body = await request<PairingResponse>('/v1/relatives/pair', {
    method: 'POST',
    body: { member_ref: ref, display_name: displayName },
    token,
  });

  const code = typeof body.code === 'string' ? body.code : '';
  if (!code) {
    throw new ApiError(502, 'Le serveur n’a pas renvoyé de code d’appairage.');
  }

  return {
    code,
    deepLink: typeof body.deep_link === 'string' ? body.deep_link : null,
    paired: body.paired === true,
    configured: body.configured === true,
    detail: typeof body.detail === 'string' ? body.detail : null,
  };
}

export interface VoiceTurn {
  /** What the server heard the patient say. Empty when it heard nothing. */
  heard: string;
  /** The approved reply, to show and to say word for word. */
  reply: string;
  language: 'fr' | 'en';
  route: string;
  /** The reply as audio, ready to play. Null when the device must read `reply` itself. */
  audioUri: string | null;
}

// Transcription, the turn and the spoken reply happen in this one call.
const VOICE_TURN_TIMEOUT_MS = 60_000;

/**
 * One recording of the patient in; what was heard and the reply out. The server
 * decides everything: the app only records, sends and plays.
 */
export async function sendVoiceTurn(
  ref: string,
  wav: Uint8Array<ArrayBuffer>,
): Promise<VoiceTurn> {
  if (DEMO_MODE) {
    throw new ApiError(503, 'L’appel vocal a besoin du serveur. Il n’est pas disponible en mode démo.');
  }

  const token = await ensureDevToken(ref);
  const body = await request<Record<string, unknown>>('/v1/voice/turn', {
    method: 'POST',
    audio: wav,
    token,
    timeoutMs: VOICE_TURN_TIMEOUT_MS,
  });

  const turn = asRecord(body.turn);
  const reply = typeof turn.reply === 'string' ? turn.reply.trim() : '';
  if (!reply) {
    throw new ApiError(502, 'Le serveur n’a pas renvoyé de réponse.');
  }

  const audio = asRecord(body.audio);
  const playable =
    audio.media_type === 'audio/wav' && typeof audio.base64 === 'string' && audio.base64.length > 0;

  return {
    heard: typeof body.heard === 'string' ? body.heard : '',
    reply,
    language: turn.language === 'fr' ? 'fr' : 'en',
    route: typeof turn.route === 'string' ? turn.route : '',
    audioUri: playable ? `data:audio/wav;base64,${audio.base64}` : null,
  };
}

export function friendlyError(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return 'Une erreur inattendue est survenue.';
}
