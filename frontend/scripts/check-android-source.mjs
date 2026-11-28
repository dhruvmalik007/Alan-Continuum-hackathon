#!/usr/bin/env node
/**
 * Checks the React Native implementation against the live Android template.
 *
 * The Android tree is a sibling of this repository. When it is absent (e.g. a
 * clean CI checkout), the script prints SKIP and exits 0; when it is present,
 * every assertion below runs and the script exits non-zero on drift.
 */
import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';

const RN_ROOT = process.cwd();
const ANDROID_ROOT =
  process.env.ANDROID_TEMPLATE ??
  path.resolve(
    RN_ROOT,
    '../../qvoery_alan_hackathon/moshi-lite/android/app/src/main/java/fr/alan/patient',
  );

const checks = [];
let failed = 0;

function check(label, condition) {
  checks.push({ label, ok: Boolean(condition) });
  if (!condition) failed += 1;
}

function read(base, relative) {
  return readFileSync(path.join(base, relative), 'utf8');
}

function contains(label, base, relative, needle) {
  const source = read(base, relative).replace(/\s+/g, ' ');
  check(label, source.includes(needle));
}

const rn = (relative) => read(RN_ROOT, relative);
const android = (relative) => read(ANDROID_ROOT, relative);

if (!existsSync(ANDROID_ROOT)) {
  console.log(`SKIP: Android template not found at ${ANDROID_ROOT}`);
  process.exit(0);
}

// --- Tokens.kt ↔ src/theme/tokens.ts ---------------------------------------
const hexes = [
  '#FBF3EA',
  '#FFFFFF',
  '#F4EBE0',
  '#5B57D6',
  '#4A46C4',
  '#1B1B1F',
  '#5F5C63',
  '#8E8A93',
  '#E7F5E9',
  '#2E7D4F',
  '#FDF0E3',
  '#9A5B12',
  '#FDEAEA',
  '#B3261E',
  '#E4DACC',
];
const rnTokens = rn('src/theme/tokens.ts');
const androidTokens = android('ui/Tokens.kt');
for (const hex of hexes) {
  const androidHex = `0xFF${hex.slice(1)}`;
  check(`token ${androidHex} in Tokens.kt`, androidTokens.includes(androidHex));
  check(`token ${hex} in tokens.ts`, rnTokens.includes(hex));
}
for (const dp of ['4.dp', '8.dp', '12.dp', '16.dp', '24.dp', '32.dp', '48.dp']) {
  check(`spacing ${dp} in Tokens.kt`, androidTokens.includes(dp));
}
for (const value of ['4,', '8,', '12,', '16,', '24,', '32,', '48,']) {
  check(`spacing ${value} in tokens.ts`, rnTokens.includes(value));
}
check('card radius 24 in Tokens.kt', androidTokens.includes('val CardRadius = 24.dp'));
check('small radius 16 in Tokens.kt', androidTokens.includes('val CardRadiusSmall = 16.dp'));
check('touch target 48 in Tokens.kt', androidTokens.includes('val TouchTarget = 48.dp'));
check('card radius 24 in tokens.ts', rnTokens.includes('card: 24'));
check('small radius 16 in tokens.ts', rnTokens.includes('small: 16'));
check('touch target 48 in tokens.ts', rnTokens.includes('touchTarget: 48'));

// --- Login.kt ↔ account.tsx + member.ts ------------------------------------
contains(
  'Login subtitle in Login.kt',
  ANDROID_ROOT,
  'ui/Login.kt',
  'Deux informations suffisent. Aucun mot de passe.',
);
contains(
  'Login subtitle in account.tsx',
  RN_ROOT,
  'src/app/(onboarding)/account.tsx',
  'Deux informations suffisent. Aucun mot de passe.',
);
contains(
  'Login legal line in Login.kt',
  ANDROID_ROOT,
  'ui/Login.kt',
  "Léa ne remplace pas un médecin. En cas d'urgence, appelez le 15.",
);
contains(
  'Login legal line in account.tsx',
  RN_ROOT,
  'src/app/(onboarding)/account.tsx',
  'Léa ne remplace pas un médecin. En cas d’urgence, appelez le 15.',
);
contains(
  'Kotlin member hash',
  ANDROID_ROOT,
  'ui/Login.kt',
  'hashCode().toUInt().toString(16).padStart(8, \'0\')',
);
contains(
  'RN member hash',
  RN_ROOT,
  'src/services/member.ts',
  "toString(16).padStart(8, '0')",
);
contains(
  'RN Java hash multiplier',
  RN_ROOT,
  'src/services/member.ts',
  'Math.imul(31, hash)',
);
contains(
  'Login validates through documents',
  ANDROID_ROOT,
  'ui/Login.kt',
  'repo.documents(ref)',
);
contains(
  'RN validates through checkMember',
  RN_ROOT,
  'src/app/(onboarding)/account.tsx',
  'await checkMember(reference)',
);

// --- Profile.kt ↔ ProfileFields.tsx ---------------------------------------
const profileCopy = [
  'Quelle opération avez-vous eue ?',
  'Quand ?',
  'Vous déplacez-vous ?',
  'Vous vivez…',
  'Autres problèmes de santé',
  'Médicaments actuels',
  'Nom de votre médecin traitant',
];
for (const copy of profileCopy) {
  contains(`Profile copy "${copy}" in Profile.kt`, ANDROID_ROOT, 'ui/Profile.kt', copy);
  contains(
    `Profile copy "${copy}" in ProfileFields.tsx`,
    RN_ROOT,
    'src/features/onboarding/ProfileFields.tsx',
    copy,
  );
}
contains(
  'Profile skip in Profile.kt',
  ANDROID_ROOT,
  'ui/Profile.kt',
  'Passer cette étape',
);
contains(
  'Profile skip in profile.tsx',
  RN_ROOT,
  'src/app/(onboarding)/profile.tsx',
  'Passer cette étape',
);
contains(
  'Profile privacy copy in Profile.kt',
  ANDROID_ROOT,
  'ui/Profile.kt',
  'Ces informations restent sur votre dossier.',
);
contains(
  'Profile privacy copy in profile.tsx',
  RN_ROOT,
  'src/app/(onboarding)/profile.tsx',
  'Ces informations restent dans votre dossier.',
);

// --- Home.kt ↔ home.tsx ----------------------------------------------------
check(
  'Home greeting in Home.kt',
  android('ui/Home.kt').includes('Bonjour $displayName'),
);
check(
  'Home greeting in home.tsx',
  rn('src/app/(app)/home.tsx').includes('Bonjour {displayName'),
);
for (const copy of ['Votre infirmière de suivi', 'Appeler Léa', 'Elle ne remplace pas un médecin']) {
  contains(`Home copy "${copy}" in Home.kt`, ANDROID_ROOT, 'ui/Home.kt', copy);
  contains(`Home copy "${copy}" in home.tsx`, RN_ROOT, 'src/app/(app)/home.tsx', copy);
}
check(
  'Home profile summary in Home.kt',
  android('ui/Home.kt').includes('ProfileSummary('),
);
check(
  'Home profile summary in home.tsx',
  rn('src/app/(app)/home.tsx').includes('Votre profil'),
);

// --- Relatives.kt ↔ relative.tsx ------------------------------------------
for (const copy of ['/start $code', 'Ouvrir Telegram', 'Appairé']) {
  contains(`Relatives copy "${copy}" in Relatives.kt`, ANDROID_ROOT, 'ui/Relatives.kt', copy);
}
for (const copy of ['/start {pairing.code}', 'Ouvrir Telegram', 'appairage']) {
  contains(`Relatives copy "${copy}" in relative.tsx`, RN_ROOT, 'src/app/(onboarding)/relative.tsx', copy);
}
contains(
  'Relatives privacy in Relatives.kt',
  ANDROID_ROOT,
  'ui/Relatives.kt',
  'Rien ne lui est transmis',
);
contains(
  'Relatives privacy in relative.tsx',
  RN_ROOT,
  'src/app/(onboarding)/relative.tsx',
  'Rien ne lui est transmis',
);

// --- MainActivity.kt ↔ store/session --------------------------------------
contains(
  'Android first-run profile gate',
  ANDROID_ROOT,
  'MainActivity.kt',
  'if (!prefs.getBoolean("profile_done", false)) showProfile = true',
);
contains(
  'RN persisted profile gate',
  RN_ROOT,
  'src/stores/onboarding.ts',
  'completed',
);
contains(
  'Android persists member ref',
  ANDROID_ROOT,
  'MainActivity.kt',
  'prefs.edit().putString("member_ref"',
);
contains(
  'RN persists member ref',
  RN_ROOT,
  'src/services/session.ts',
  'SecureStore.setItemAsync',
);

// --- Route shape -----------------------------------------------------------
for (const route of ['welcome', 'account', 'profile', 'permissions', 'relative']) {
  check(
    `onboarding route ${route}.tsx`,
    existsSync(path.join(RN_ROOT, `src/app/(onboarding)/${route}.tsx`)),
  );
}
check(
  'app home.tsx',
  existsSync(path.join(RN_ROOT, 'src/app/(app)/home.tsx')),
);
check(
  'app edit-profile.tsx',
  existsSync(path.join(RN_ROOT, 'src/app/(app)/edit-profile.tsx')),
);

for (const { label, ok } of checks) {
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${label}`);
}
const passed = checks.length - failed;
console.log(`\nAndroid source parity: ${passed}/${checks.length} checks passed`);
if (failed > 0) {
  process.exit(1);
}
