/**
 * Design tokens sampled from the Android reference build
 * (`moshi-lite/android/.../ui/Tokens.kt`), so the React Native app reads as the
 * same product rather than a redesign.
 */
export const colors = {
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
  border: '#E4DACC',
  transparent: 'transparent',
} as const;

export const spacing = {
  xxs: 4,
  xs: 8,
  sm: 12,
  md: 16,
  lg: 24,
  xl: 32,
  xxl: 48,
} as const;

export const radius = {
  card: 24,
  small: 16,
  pill: 999,
} as const;

export const layout = {
  screenPadding: spacing.lg,
  touchTarget: 48,
  buttonHeight: 60,
} as const;

export const typography = {
  title: { fontSize: 28, fontWeight: '700' as const },
  cardTitle: { fontSize: 18, fontWeight: '600' as const },
  body: { fontSize: 17, fontWeight: '400' as const },
  label: { fontSize: 15, fontWeight: '600' as const },
  meta: { fontSize: 12, fontWeight: '400' as const },
  button: { fontSize: 17, fontWeight: '600' as const },
} as const;
