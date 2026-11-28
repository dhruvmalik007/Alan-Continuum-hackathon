import { StyleSheet, Text, View } from 'react-native';

import { colors, radius, spacing, typography } from '@/theme/tokens';

export type PillTone = 'ok' | 'warn' | 'alert' | 'neutral';

const TONES: Record<PillTone, { background: string; ink: string }> = {
  ok: { background: colors.badgeOkBg, ink: colors.badgeOkFg },
  warn: { background: colors.badgeWarnBg, ink: colors.badgeWarnFg },
  alert: { background: colors.badgeAlertBg, ink: colors.badgeAlertFg },
  neutral: { background: colors.surfaceSunken, ink: colors.inkSecondary },
};

export function Pill({ label, tone = 'neutral' }: { label: string; tone?: PillTone }) {
  const palette = TONES[tone];
  return (
    <View style={[styles.pill, { backgroundColor: palette.background }]}>
      <Text style={[styles.label, { color: palette.ink }]}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  pill: {
    borderRadius: radius.pill,
    paddingHorizontal: spacing.sm,
    paddingVertical: 4,
    alignSelf: 'flex-start',
  },
  label: {
    fontSize: typography.meta.fontSize,
    fontWeight: '600',
  },
});
