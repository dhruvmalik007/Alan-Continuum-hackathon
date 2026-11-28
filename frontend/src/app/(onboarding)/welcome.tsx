import { useRouter } from 'expo-router';
import { StyleSheet, Text, View } from 'react-native';

import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Screen } from '@/components/ui/Screen';
import { StepRow } from '@/components/ui/Info';
import { colors, spacing, typography } from '@/theme/tokens';

export default function WelcomeScreen() {
  const router = useRouter();

  return (
    <Screen>
      <View style={styles.hero}>
        <View style={styles.brandCircle}>
          <Text style={styles.brandLetter}>L</Text>
        </View>
        <Text style={styles.title}>Léa</Text>
        <Text style={styles.subtitle}>Votre infirmière de suivi, par téléphone</Text>
      </View>

      <Card style={styles.card}>
        <Text style={styles.cardTitle}>Pour commencer</Text>
        <Text style={styles.cardMeta}>
          Trois étapes. Aucun mot de passe, et rien n’est partagé sans votre accord.
        </Text>
        <View style={styles.steps}>
          <StepRow number={1} label="Votre nom et votre année de naissance" />
          <StepRow number={2} label="Votre profil de santé, si vous le souhaitez" />
          <StepRow number={3} label="Un proche à prévenir, plus tard si vous préférez" />
        </View>
      </Card>

      <View style={styles.actions}>
        <Button
          label="Commencer"
          onPress={() => router.push('/(onboarding)/account')}
          accessibilityHint="Ouvre la création de votre dossier"
        />
        <Text style={styles.legal}>
          Léa ne remplace pas un médecin. En cas d’urgence, appelez le 15.
        </Text>
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  hero: {
    alignItems: 'center',
    paddingTop: spacing.xxl,
    paddingBottom: spacing.xl,
  },
  brandCircle: {
    width: 88,
    height: 88,
    borderRadius: 44,
    backgroundColor: colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
  },
  brandLetter: {
    fontSize: 38,
    fontWeight: '700',
    color: colors.onPrimary,
  },
  title: {
    ...typography.title,
    fontSize: 34,
    color: colors.ink,
    marginTop: spacing.lg,
  },
  subtitle: {
    fontSize: 16,
    lineHeight: 23,
    color: colors.inkSecondary,
    textAlign: 'center',
    marginTop: spacing.xxs,
    maxWidth: 300,
  },
  card: {
    gap: spacing.xs,
  },
  cardTitle: {
    ...typography.cardTitle,
    color: colors.ink,
  },
  cardMeta: {
    fontSize: 14,
    lineHeight: 20,
    color: colors.inkSecondary,
  },
  steps: {
    marginTop: spacing.xs,
  },
  actions: {
    marginTop: spacing.lg,
    gap: spacing.sm,
  },
  legal: {
    ...typography.meta,
    lineHeight: 18,
    color: colors.inkTertiary,
    textAlign: 'center',
  },
});
