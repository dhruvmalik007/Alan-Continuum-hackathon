export type PermissionState = 'unknown' | 'granted' | 'denied' | 'unavailable';

export type Mobility = 'seul' | 'aide' | 'fauteuil';
export type LivesWith = 'seul' | 'famille' | 'ehpad';
export type IndependenceStatus = 'independent' | 'not_independent';

/**
 * What the patient tells us during onboarding.
 *
 * Every field is optional except the display name and birth year: the Android
 * template treats an empty profile as valid and lets the agent ask more
 * questions instead of blocking an 84-year-old on a form.
 */
export interface PatientProfile {
  displayName: string;
  birthYear: string;
  weightKg: string;
  surgery: string;
  surgeryDate: string;
  mobility: Mobility;
  livesWith: LivesWith;
  conditions: string[];
  medications: string[];
  gpName: string;
  independenceStatus: IndependenceStatus | '';
  participationConsent: boolean | null;
  notificationConsent: boolean | null;
}

export interface ScreeningDecision {
  decision: 'PASS' | 'CANCEL';
  reason_code: string;
  policy_version: string;
}

export interface Pairing {
  code: string;
  deepLink: string | null;
  paired: boolean;
  configured: boolean;
  detail: string | null;
}

export interface OnboardingPermissions {
  microphone: PermissionState;
  notifications: PermissionState;
}

/**
 * The only object written to the keychain.
 *
 * A `mem_` reference, the profile the patient typed, and two permission
 * booleans. There is no session token here: the token is stored separately by
 * the API client and is scoped to the same reference.
 */
export interface PersistedSession {
  memberRef: string;
  displayName: string;
  birthYear: string;
  profile: PatientProfile;
  permissions: OnboardingPermissions;
  pairing: Pairing | null;
  screeningDecision: ScreeningDecision | null;
  completed: boolean;
}
