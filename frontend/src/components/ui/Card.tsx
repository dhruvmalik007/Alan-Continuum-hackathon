import type { ReactNode } from 'react';
import { StyleSheet, View, type ViewProps } from 'react-native';

import { colors, radius, spacing } from '@/theme/tokens';

interface CardProps extends ViewProps {
  children: ReactNode;
  sunken?: boolean;
}

export function Card({ children, sunken = false, style, ...rest }: CardProps) {
  return (
    <View style={[styles.card, sunken ? styles.sunken : null, style]} {...rest}>
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.surface,
    borderRadius: radius.card,
    padding: spacing.md,
  },
  sunken: {
    backgroundColor: colors.surfaceSunken,
  },
});
