import { create } from 'zustand';

import { createEmptyProfile } from '@/features/onboarding/validation';
import { clearSession, loadSession, saveSession } from '@/services/session';
import type {
  OnboardingPermissions,
  Pairing,
  PatientProfile,
  PersistedSession,
  ScreeningDecision,
} from '@/types';

interface AccountInput {
  displayName: string;
  birthYear: string;
  memberRef: string;
}

interface OnboardingStore extends PersistedSession {
  hydrated: boolean;
  hydrate: () => Promise<void>;
  setAccount: (input: AccountInput) => void;
  setProfile: (profile: PatientProfile) => void;
  setPermission: (key: keyof OnboardingPermissions, value: OnboardingPermissions[keyof OnboardingPermissions]) => void;
  setPairing: (pairing: Pairing) => void;
  setScreeningDecision: (decision: ScreeningDecision | null) => void;
  complete: () => void;
  reset: () => Promise<void>;
}

const INITIAL_PERMISSIONS: OnboardingPermissions = {
  microphone: 'unknown',
  notifications: 'unknown',
};

const INITIAL = {
  memberRef: '',
  displayName: '',
  birthYear: '',
  profile: createEmptyProfile(),
  permissions: INITIAL_PERMISSIONS,
  pairing: null as Pairing | null,
  screeningDecision: null as ScreeningDecision | null,
  completed: false,
};

function snapshot(state: OnboardingStore): PersistedSession | null {
  if (!state.memberRef) return null;
  return {
    memberRef: state.memberRef,
    displayName: state.displayName,
    birthYear: state.birthYear,
    profile: state.profile,
    permissions: state.permissions,
    pairing: state.pairing,
    screeningDecision: state.screeningDecision,
    completed: state.completed,
  };
}

function persist(state: OnboardingStore): void {
  const session = snapshot(state);
  if (!session) return;
  void saveSession(session).catch(() => {
    // A keychain write failure must not block the flow; the screen still holds
    // the state for this session and the patient can continue.
  });
}

export const useOnboardingStore = create<OnboardingStore>()((set, get) => ({
  ...INITIAL,
  hydrated: false,

  hydrate: async () => {
    const saved = await loadSession();
    if (saved) {
      set({
        ...saved,
        profile: { ...createEmptyProfile(), ...saved.profile },
        permissions: { ...INITIAL_PERMISSIONS, ...saved.permissions },
        screeningDecision: saved.screeningDecision ?? null,
        hydrated: true,
      });
    } else {
      set({ hydrated: true });
    }
  },

  setAccount: ({ displayName, birthYear, memberRef }) => {
    set((state) => ({
      memberRef,
      displayName,
      birthYear,
      profile: { ...state.profile, displayName, birthYear },
      screeningDecision: null,
    }));
    persist(get());
  },

  setProfile: (profile) => {
    set({ profile });
    persist(get());
  },

  setPermission: (key, value) => {
    set((state) => ({ permissions: { ...state.permissions, [key]: value } }));
    persist(get());
  },

  setPairing: (pairing) => {
    set({ pairing });
    persist(get());
  },

  setScreeningDecision: (screeningDecision) => {
    set({ screeningDecision });
    persist(get());
  },

  complete: () => {
    set({ completed: true });
    persist(get());
  },

  reset: async () => {
    await clearSession();
    set({ ...INITIAL, hydrated: true });
  },
}));
