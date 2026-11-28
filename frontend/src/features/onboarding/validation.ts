import type { PatientProfile } from '@/types';

export interface AccountValidation {
  ok: boolean;
  nameError?: string;
  birthYearError?: string;
}

export function createEmptyProfile(displayName = '', birthYear = ''): PatientProfile {
  return {
    displayName,
    birthYear,
    weightKg: '',
    surgery: '',
    surgeryDate: '',
    mobility: 'seul',
    livesWith: 'seul',
    conditions: [],
    medications: [],
    gpName: '',
    independenceStatus: '',
    participationConsent: null,
    notificationConsent: null,
  };
}

export function validateAccount(name: string, birthYear: string): AccountValidation {
  const trimmedName = name.trim();
  const trimmedYear = birthYear.trim();
  const currentYear = new Date().getFullYear();

  const nameError =
    trimmedName.length < 2 ? 'Indiquez au moins deux caractères.' : undefined;

  let birthYearError: string | undefined;
  if (!/^\d{4}$/.test(trimmedYear)) {
    birthYearError = 'Quatre chiffres, par exemple 1942.';
  } else {
    const year = Number.parseInt(trimmedYear, 10);
    if (year < 1900 || year > currentYear) {
      birthYearError = `Une année entre 1900 et ${currentYear}.`;
    }
  }

  return {
    ok: !nameError && !birthYearError,
    nameError,
    birthYearError,
  };
}

export function splitList(raw: string): string[] {
  return raw
    .split(/[,;]/)
    .map((item) => item.trim())
    .filter(Boolean);
}

export function joinList(values: string[]): string {
  return values.join(', ');
}

/**
 * Wire shape accepted by `PUT /v1/members/{ref}/profile`.
 *
 * Same keys as the Kotlin `PatientProfile.toJson()`: empty free-text fields are
 * omitted, arrays are always sent, and the reference is in the path — not the
 * body.
 */
export function profileToPayload(profile: PatientProfile): Record<string, unknown> {
  const payload: Record<string, unknown> = {
    mobility: profile.mobility,
    lives_with: profile.livesWith,
    conditions: profile.conditions,
    medications: profile.medications,
  };

  if (profile.displayName.trim()) {
    payload.display_name = profile.displayName.trim();
  }
  if (/^\d{4}$/.test(profile.birthYear.trim())) {
    payload.birth_year = Number.parseInt(profile.birthYear.trim(), 10);
  }
  if (profile.weightKg.trim()) {
    const weight = Number.parseFloat(profile.weightKg.trim().replace(',', '.'));
    if (Number.isFinite(weight) && weight > 0) {
      payload.weight_kg = weight;
    }
  }
  if (profile.surgery.trim()) {
    payload.surgery = profile.surgery.trim();
  }
  if (profile.surgeryDate.trim()) {
    payload.surgery_date = profile.surgeryDate.trim();
  }
  if (profile.gpName.trim()) {
    payload.gp_name = profile.gpName.trim();
  }
  if (profile.independenceStatus) {
    payload.intake_case = {
      independence_status: profile.independenceStatus,
      entered_by_role: 'patient',
      submitted_at: new Date().toISOString(),
      evidence_ref: 'app:onboarding-v1',
    };
  }
  if (profile.participationConsent !== null) {
    payload.consent = {
      participation: profile.participationConsent,
      notification_permission: profile.notificationConsent === true,
    };
  }

  return payload;
}
