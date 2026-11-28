import { Platform } from 'react-native';
import * as SecureStore from 'expo-secure-store';

import type { PersistedSession } from '@/types';

const SESSION_KEY = 'alf.session.v1';
const TOKEN_KEY = 'alf.devToken.v1';
const AUTH_TOKEN_KEY = 'alf.authDevToken.v1';

interface WebStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

function webStorage(): WebStorage | null {
  const candidate = (globalThis as { localStorage?: WebStorage }).localStorage;
  return candidate ?? null;
}

/**
 * SecureStore on native; localStorage on web only so the flow can be reviewed
 * in a browser. The web build is a demo surface — it is not the patient build.
 */
async function read(key: string): Promise<string | null> {
  if (Platform.OS === 'web') {
    try {
      return webStorage()?.getItem(key) ?? null;
    } catch {
      return null;
    }
  }
  try {
    return await SecureStore.getItemAsync(key);
  } catch {
    return null;
  }
}

async function write(key: string, value: string): Promise<void> {
  if (Platform.OS === 'web') {
    try {
      webStorage()?.setItem(key, value);
    } catch {
      // A blocked localStorage must not break onboarding.
    }
    return;
  }
  await SecureStore.setItemAsync(key, value);
}

async function remove(key: string): Promise<void> {
  if (Platform.OS === 'web') {
    try {
      webStorage()?.removeItem(key);
    } catch {
      // ignore
    }
    return;
  }
  await SecureStore.deleteItemAsync(key);
}

export async function loadSession(): Promise<PersistedSession | null> {
  const raw = await read(SESSION_KEY);
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as Partial<PersistedSession>;
    if (!parsed.memberRef || !parsed.profile) return null;
    return parsed as PersistedSession;
  } catch {
    return null;
  }
}

export async function saveSession(session: PersistedSession): Promise<void> {
  await write(SESSION_KEY, JSON.stringify(session));
}

export async function clearSession(): Promise<void> {
  await remove(SESSION_KEY);
}

interface StoredToken {
  ref: string;
  token: string;
}

export async function getDevToken(ref: string): Promise<string | null> {
  const raw = await read(TOKEN_KEY);
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as StoredToken;
    return parsed.ref === ref ? parsed.token : null;
  } catch {
    return null;
  }
}

export async function setDevToken(ref: string, token: string): Promise<void> {
  await write(TOKEN_KEY, JSON.stringify({ ref, token } satisfies StoredToken));
}

/** Member-scoped demo identity for continuum-auth-service (AUTH_MODE=dev). */
export async function getAuthDevToken(): Promise<string | null> {
  return read(AUTH_TOKEN_KEY);
}

export async function setAuthDevToken(token: string): Promise<void> {
  await write(AUTH_TOKEN_KEY, token);
}

export async function clearAuthDevToken(): Promise<void> {
  await remove(AUTH_TOKEN_KEY);
}

/** Clear the main API dev token on sign-out. */
export async function clearDevToken(): Promise<void> {
  await remove(TOKEN_KEY);
}
