import { StyleSheet, Text, View } from 'react-native';

import { colors, spacing, typography } from '@/theme/tokens';
import { TextButton } from '@/components/ui/TextButton';

interface ProgressHeaderProps {
  step: number;
  total?: number;
  title: string;
  subtitle?: string;
  onBack?: () => void;
}

export function ProgressHeader({
  step,
  total = 4,
  title,
  subtitle,
  onBack,
}: ProgressHeaderProps) {
  return (
    <View style={styles.wrap}>
      <View style={styles.topRow}>
        {onBack ? (
          <TextButton label="‹ Retour" onPress={onBack} align="left" />
        ) : (
          <View style={styles.backPlaceholder} />
        )}
        <Text style={styles.step}>{`Étape ${step} sur ${total}`}</Text>
      </View>

      <View
        accessibilityRole="progressbar"
        accessibilityLabel={`Étape ${step} sur ${total}`}
        accessibilityValue={{ min: 1, max: total, now: step }}
        style={styles.track}
      >
        {Array.from({ length: total }, (_, index) => (
          <View
            key={index}
            style={[styles.segment, index < step ? styles.filled : null]}
          />
        ))}
      </View>

      <Text style={styles.title}>{title}</Text>
      {subtitle ? <Text style={styles.subtitle}>{subtitle}</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    gap: spacing.xs,
    marginBottom: spacing.md,
  },
  topRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    minHeight: 40,
  },
  backPlaceholder: {
    width: 72,
  },
  step: {
    ...typography.meta,
    color: colors.inkTertiary,
    textTransform: 'uppercase',
    letterSpacing: 0.6,
  },
  track: {
    flexDirection: 'row',
    gap: spacing.xxs,
    marginTop: spacing.xxs,
  },
  segment: {
    flex: 1,
    height: 4,
    borderRadius: 2,
    backgroundColor: colors.rail,
  },
  filled: {
    backgroundColor: colors.primary,
  },
  title: {
    ...typography.title,
    color: colors.ink,
    marginTop: spacing.sm,
  },
  subtitle: {
    fontSize: 16,
    lineHeight: 23,
    color: colors.inkSecondary,
  },
});
