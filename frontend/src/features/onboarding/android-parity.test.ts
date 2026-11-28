import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';

import { colors, layout, radius, spacing } from '@/theme/tokens';

const read = (relative: string): string =>
  readFileSync(path.join(process.cwd(), relative), 'utf8');

const exists = (relative: string): boolean =>
  existsSync(path.join(process.cwd(), relative));

/**
 * Values read from `moshi-lite/android/.../ui/Tokens.kt` (lines 16–45 for
 * colours, 59–72 for spacing, radii and touch target). Pinning them here makes
 * a token drift fail the suite instead of silently redesigning the app.
 */
describe('Android template parity', () => {
  it('keeps the exact Tokens.kt colour palette', () => {
    expect(colors).toMatchObject({
      ground: '#FBF3EA',
      surface: '#FFFFFF',
      surfaceSunken: '#F4EBE0',
      primary: '#5B57D6',
      primaryDim: '#4A46C4',
      onPrimary: '#FFFFFF',
      ink: '#1B1B1F',
      inkSecondary: '#5F5C63',
      inkTertiary: '#8E8A93',
      badgeOkBg: '#E7F5E9',
      badgeOkFg: '#2E7D4F',
      badgeWarnBg: '#FDF0E3',
      badgeWarnFg: '#9A5B12',
      badgeAlertBg: '#FDEAEA',
      badgeAlertFg: '#B3261E',
      rail: '#E4DACC',
    });
  });

  it('keeps the Tokens.kt spacing scale, radii and touch target', () => {
    expect(spacing).toEqual({
      xxs: 4,
      xs: 8,
      sm: 12,
      md: 16,
      lg: 24,
      xl: 32,
      xxl: 48,
    });
    expect(radius.card).toBe(24);
    expect(radius.small).toBe(16);
    expect(layout.touchTarget).toBe(48);
    expect(layout.buttonHeight).toBe(60); // Login.kt button height
  });

  it('keeps the five onboarding routes and the home route', () => {
    for (const route of ['welcome', 'account', 'profile', 'permissions', 'relative']) {
      expect(exists(`src/app/(onboarding)/${route}.tsx`)).toBe(true);
    }
    expect(exists('src/app/(app)/home.tsx')).toBe(true);
    expect(exists('src/app/(app)/edit-profile.tsx')).toBe(true);
  });

  it('carries the Android French copy in the matching React Native screens', () => {
    expect(read('src/app/(onboarding)/account.tsx')).toContain(
      'Deux informations suffisent. Aucun mot de passe.',
    );
    expect(read('src/app/(onboarding)/account.tsx')).toContain(
      'Léa ne remplace pas un médecin. En cas d’urgence, appelez le 15.',
    );
    expect(read('src/features/onboarding/ProfileFields.tsx')).toContain(
      'Quelle opération avez-vous eue ?',
    );
    expect(read('src/features/onboarding/ProfileFields.tsx')).toContain(
      'Médicaments actuels',
    );
    expect(read('src/app/(onboarding)/profile.tsx')).toContain('Passer cette étape');
    expect(read('src/app/(app)/home.tsx')).toContain('Votre infirmière de suivi');
    expect(read('src/app/(app)/home.tsx')).toContain('Appeler Léa');
    expect(read('src/app/(onboarding)/relative.tsx')).toContain('/start {pairing.code}');
    expect(read('src/app/(onboarding)/relative.tsx')).toContain('Ouvrir Telegram');
  });

  it('keeps the Java-compatible member derivation used by Login.kt', () => {
    expect(read('src/services/member.ts')).toContain('Math.imul(31, hash)');
    expect(read('src/services/member.ts')).toContain("toString(16).padStart(8, '0')");
    expect(read('src/app/(onboarding)/account.tsx')).toContain(
      'await checkMember(reference)',
    );
  });
});
