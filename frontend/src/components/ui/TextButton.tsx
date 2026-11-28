import { Pressable, StyleSheet, Text } from 'react-native';

import { colors, layout, spacing, typography } from '@/theme/tokens';

interface TextButtonProps {
  label: string;
  onPress: () => void;
  align?: 'left' | 'center';
  accessibilityHint?: string;
}

export function TextButton({
  label,
  onPress,
  align = 'center',
  accessibilityHint,
}: TextButtonProps) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityHint={accessibilityHint}
      onPress={onPress}
      style={({ pressed }) => [
        styles.base,
        align === 'left' ? styles.left : styles.center,
        pressed ? styles.pressed : null,
      ]}
    >
      <Text style={styles.label}>{label}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  base: {
    minHeight: layout.touchTarget,
    justifyContent: 'center',
  },
  left: {
    alignItems: 'flex-start',
  },
  center: {
    alignItems: 'center',
  },
  pressed: {
    opacity: 0.6,
  },
  label: {
    ...typography.label,
    color: colors.inkSecondary,
    paddingVertical: spacing.xs,
  },
});
