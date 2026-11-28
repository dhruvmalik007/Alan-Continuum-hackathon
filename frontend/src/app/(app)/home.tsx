import { useRouter } from 'expo-router';
import {
  Pressable,
  StyleSheet,
  Text,
  View,
} from 'react-native';

import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Pill } from '@/components/ui/Pill';
import { Screen } from '@/components/ui/Screen';
import { useOnboardingStore } from '@/stores/onboarding';
import { colors, spacing, typography } from '@/theme/tokens';

export default function HomeScreen() {
  const router = useRouter();
  const displayName = useOnboardingStore((state) => state.displayName);
  const profile = useOnboardingStore((state) => state.profile);
  const pairing = useOnboardingStore((state) => state.pairing);
  const screeningDecision = useOnboardingStore((state) => state.screeningDecision);

  const today = new Intl.DateTimeFormat('fr-FR', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
  }).format(new Date());
  const dateLabel = today.charAt(0).toUpperCase() + today.slice(1);

  const profileComplete = Boolean(
    profile.surgery ||
      profile.weightKg ||
      profile.conditions.length > 0 ||
      profile.medications.length > 0 ||
      profile.gpName,
  );

  return (
    <Screen>
      <View style={styles.header}>
        <Text style={styles.greeting}>
          Bonjour {displayName || 'à vous'}
        </Text>
        <Text style={styles.date}>{dateLabel}</Text>
      </View>

      <Card style={styles.agentCard}>
        <View style={styles.agentRow}>
          <View style={styles.avatar}>
            <Text style={styles.avatarLetter}>L</Text>
          </View>
          <View style={styles.flex}>
            <Text style={styles.agentName}>Léa</Text>
            <Text style={styles.agentRole}>Votre infirmière de suivi</Text>
          </View>
          <Pill label="Disponible" tone="ok" />
        </View>
      </Card>

      <Card style={styles.summaryCard}>
        <View style={styles.summaryRow}>
          <View style={styles.flex}>
            <Text style={styles.summaryTitle}>Recommandation de suivi</Text>
            <Text style={styles.summaryMeta}>
              {screeningDecision
                ? screeningDecision.decision === 'PASS'
                  ? 'Votre dossier est éligible au suivi téléphonique.'
                  : 'Un professionnel doit vérifier votre dossier avant l’appel.'
                : 'Complétez votre profil pour obtenir une recommandation.'}
            </Text>
          </View>
          <Pill
            label={
              screeningDecision
                ? screeningDecision.decision === 'PASS'
                  ? 'Appel recommandé'
                  : 'Revue nécessaire'
                : 'À compléter'
            }
            tone={
              screeningDecision
                ? screeningDecision.decision === 'PASS'
                  ? 'ok'
                  : 'warn'
                : 'warn'
            }
          />
        </View>
      </Card>

      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Modifier votre profil"
        onPress={() => router.push('/(app)/edit-profile')}
        style={({ pressed }) => [pressed ? styles.pressed : null]}
      >
        <Card style={styles.summaryCard}>
          <View style={styles.summaryRow}>
            <View style={styles.flex}>
              <Text style={styles.summaryTitle}>Votre profil</Text>
              <Text style={styles.summaryMeta}>
                {profileComplete
                  ? [
                      profile.surgery || null,
                      profile.weightKg ? `${profile.weightKg} kg` : null,
                      profile.medications.length > 0
                        ? `${profile.medications.length} médicament(s)`
                        : null,
                    ]
                      .filter(Boolean)
                      .join(' · ')
                  : 'Compléter votre opération et vos médicaments'}
              </Text>
            </View>
            <Pill
              label={profileComplete ? 'Complet' : 'À faire'}
              tone={profileComplete ? 'ok' : 'warn'}
            />
          </View>
        </Card>
      </Pressable>

      <Card style={styles.summaryCard}>
        <View style={styles.summaryRow}>
          <View style={styles.flex}>
            <Text style={styles.summaryTitle}>Votre proche</Text>
            <Text style={styles.summaryMeta}>
              {pairing
                ? pairing.paired
                  ? 'Peut recevoir vos alertes'
                  : `Code ${pairing.code} à envoyer au robot`
                : 'Pas encore invité'}
            </Text>
          </View>
          <Pill
            label={pairing?.paired ? 'Appairé' : 'En attente'}
            tone={pairing?.paired ? 'ok' : 'warn'}
          />
        </View>
      </Card>

      <View style={styles.callBlock}>
        <Text style={styles.callNote}>
          Parlez à Léa quand vous voulez. Elle vous répond à voix haute.
        </Text>
        <Button
          label="Appeler Léa"
          onPress={() => router.push('/(app)/call')}
          accessibilityHint="Ouvre l’appel vocal avec Léa"
        />
      </View>

      <Text style={styles.footer}>
        Léa connaît vos symptômes en cours et vos préférences. Elle ne remplace
        pas un médecin. En cas d’urgence, appelez le 15.
      </Text>
    </Screen>
  );
}

const styles = StyleSheet.create({
  header: {
    paddingTop: spacing.lg,
    paddingBottom: spacing.lg,
  },
  greeting: {
    ...typography.title,
    color: colors.ink,
  },
  date: {
    fontSize: 16,
    color: colors.inkSecondary,
    marginTop: 2,
  },
  agentCard: {
    marginBottom: spacing.xs,
  },
  agentRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.sm,
  },
  avatar: {
    width: 56,
    height: 56,
    borderRadius: 28,
    backgroundColor: colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
  },
  avatarLetter: {
    fontSize: 22,
    fontWeight: '700',
    color: colors.onPrimary,
  },
  flex: {
    flex: 1,
  },
  agentName: {
    fontSize: 18,
    fontWeight: '700',
    color: colors.ink,
  },
  agentRole: {
    fontSize: 13,
    color: colors.inkSecondary,
  },
  summaryCard: {
    marginTop: spacing.xs,
  },
  summaryRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.sm,
  },
  summaryTitle: {
    fontSize: 16,
    fontWeight: '600',
    color: colors.ink,
  },
  summaryMeta: {
    ...typography.meta,
    lineHeight: 17,
    color: colors.inkSecondary,
    marginTop: 2,
  },
  pressed: {
    opacity: 0.82,
  },
  callBlock: {
    marginTop: spacing.lg,
    gap: spacing.xs,
  },
  callNote: {
    fontSize: 14,
    color: colors.inkSecondary,
    lineHeight: 20,
  },
  footer: {
    ...typography.meta,
    lineHeight: 18,
    color: colors.inkTertiary,
    textAlign: 'center',
    marginTop: spacing.lg,
    paddingBottom: spacing.md,
  },
});
