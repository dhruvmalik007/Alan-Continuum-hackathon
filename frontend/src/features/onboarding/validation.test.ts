import { describe, expect, it } from 'vitest';

import {
  createEmptyProfile,
  joinList,
  profileToPayload,
  splitList,
  validateAccount,
} from './validation';

describe('validateAccount', () => {
  it('accepts a plausible patient', () => {
    expect(validateAccount('Jeanne', '1942')).toEqual({ ok: true });
  });

  it('rejects a name that is too short', () => {
    const result = validateAccount('J', '1942');
    expect(result.ok).toBe(false);
    expect(result.nameError).toBeDefined();
  });

  it('requires four digits and a realistic year', () => {
    expect(validateAccount('Jeanne', '42').ok).toBe(false);
    expect(validateAccount('Jeanne', '1800').ok).toBe(false);
    expect(validateAccount('Jeanne', String(new Date().getFullYear() + 1)).ok).toBe(
      false,
    );
  });
});

describe('list helpers', () => {
  it('splits on commas and semicolons, trimming empties', () => {
    expect(splitList('HTA, diabète ;  , insuffisance cardiaque')).toEqual([
      'HTA',
      'diabète',
      'insuffisance cardiaque',
    ]);
  });

  it('joins back for editing', () => {
    expect(joinList(['Kardégic', 'Lasilix'])).toBe('Kardégic, Lasilix');
  });
});

describe('profileToPayload', () => {
  it('sends the same keys as the Kotlin PatientProfile', () => {
    const profile = {
      ...createEmptyProfile('Jeanne', '1942'),
      weightKg: '62,5',
      surgery: 'Prothèse de hanche',
      surgeryDate: '20 novembre',
      mobility: 'aide' as const,
      livesWith: 'famille' as const,
      conditions: ['HTA', 'Diabète'],
      medications: ['Kardégic'],
      gpName: 'Dr Martin',
    };

    expect(profileToPayload(profile)).toEqual({
      display_name: 'Jeanne',
      birth_year: 1942,
      weight_kg: 62.5,
      surgery: 'Prothèse de hanche',
      surgery_date: '20 novembre',
      mobility: 'aide',
      lives_with: 'famille',
      conditions: ['HTA', 'Diabète'],
      medications: ['Kardégic'],
      gp_name: 'Dr Martin',
    });
  });

  it('omits empty free text but keeps the arrays and choices', () => {
    expect(profileToPayload(createEmptyProfile())).toEqual({
      mobility: 'seul',
      lives_with: 'seul',
      conditions: [],
      medications: [],
    });
  });
  it('sends an explicit intake declaration and consent when the patient gave them', () => {
    const payload = profileToPayload({
      ...createEmptyProfile('Jeanne', '1946'),
      independenceStatus: 'independent',
      participationConsent: true,
      notificationConsent: false,
    });

    expect(payload.intake_case).toEqual({
      independence_status: 'independent',
      entered_by_role: 'patient',
      submitted_at: expect.any(String),
      evidence_ref: 'app:onboarding-v1',
    });
    expect(payload.consent).toEqual({
      participation: true,
      notification_permission: false,
    });
  });
});
