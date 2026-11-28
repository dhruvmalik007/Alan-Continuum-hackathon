import { Pressable, StyleSheet, Text, View } from 'react-native';

import { colors, layout, radius, spacing, typography } from '@/theme/tokens';

export interface Choice<T extends string> {
  value: T;
  label: string;
}

interface ChoiceRowProps<T extends string> {
  label: string;
  options: readonly Choice<T>[];
  selected: T;
  onSelect: (value: T) => void;
}

export function ChoiceRow<T extends string>({
  label,
  options,
  selected,
  onSelect,
}: ChoiceRowProps<T>) {
  return (
    <View style={styles.wrap}>
      <Text style={styles.label}>{label}</Text>
      <View style={styles.row}>
        {options.map((option) => {
          const active = option.value === selected;
          return (
            <Pressable
              key={option.value}
              accessibilityRole="radio"
              accessibilityLabel={option.label}
              accessibilityState={{ selected: active, checked: active }}
              aria-checked={active}
              onPress={() => onSelect(option.value)}
              style={({ pressed }) => [
                styles.option,
                active ? styles.active : null,
                pressed ? styles.pressed : null,
              ]}
            >
              <Text style={[styles.optionLabel, active ? styles.activeLabel : null]}>
                {option.label}
              </Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    gap: spacing.xxs,
  },
  label: {
    ...typography.label,
    color: colors.ink,
  },
  row: {
    flexDirection: 'row',
    gap: spacing.xs,
  },
  option: {
    flex: 1,
    minHeight: layout.touchTarget,
    borderRadius: radius.small,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: spacing.xxs,
  },
  active: {
    backgroundColor: colors.primary,
    borderColor: colors.primary,
  },
  pressed: {
    opacity: 0.85,
  },
  optionLabel: {
    fontSize: 14,
    color: colors.ink,
    textAlign: 'center',
  },
  activeLabel: {
    color: colors.onPrimary,
    fontWeight: '600',
  },
});
