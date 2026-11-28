import { StyleSheet, Text, View } from 'react-native';

import { colors, radius, spacing, typography } from '@/theme/tokens';

export function StepRow({ number, label }: { number: number; label: string }) {
  return (
    <View style={styles.row}>
      <View style={styles.circle}>
        <Text style={styles.number}>{number}</Text>
      </View>
      <Text style={styles.label}>{label}</Text>
    </View>
  );
}

export function Notice({
  message,
  tone = 'alert',
}: {
  message: string;
  tone?: 'alert' | 'warn' | 'ok';
}) {
  const background =
    tone === 'ok'
      ? colors.badgeOkBg
      : tone === 'warn'
        ? colors.badgeWarnBg
        : colors.badgeAlertBg;
  const ink =
    tone === 'ok'
      ? colors.badgeOkFg
      : tone === 'warn'
        ? colors.badgeWarnFg
        : colors.badgeAlertFg;

  return (
    <View style={[styles.notice, { backgroundColor: background }]}>
      <Text style={[styles.noticeText, { color: ink }]}>{message}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.sm,
    paddingVertical: spacing.xs,
  },
  circle: {
    width: 28,
    height: 28,
    borderRadius: 14,
    backgroundColor: colors.surfaceSunken,
    alignItems: 'center',
    justifyContent: 'center',
  },
  number: {
    fontSize: 13,
    fontWeight: '700',
    color: colors.primary,
  },
  label: {
    flex: 1,
    fontSize: 15,
    lineHeight: 21,
    color: colors.ink,
  },
  notice: {
    borderRadius: radius.small,
    padding: spacing.sm,
  },
  noticeText: {
    fontSize: 14,
    lineHeight: 20,
  },
});
