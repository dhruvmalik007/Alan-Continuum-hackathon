import { useState } from 'react';
import { useRouter } from 'expo-router';
import { StyleSheet, Text, View } from 'react-native';

import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Notice } from '@/components/ui/Info';
import { Screen } from '@/components/ui/Screen';
import { TextButton } from '@/components/ui/TextButton';
import { ProfileFields } from '@/features/onboarding/ProfileFields';
import { ProgressHeader } from '@/features/onboarding/ProgressHeader';
import { saveProfile, friendlyError } from '@/services/api';
import { useOnboardingStore } from '@/stores/onboarding';
import { useAuthStore } from '@/stores/auth';
import { colors, spacing, typography } from '@/theme/tokens';
import type { PatientProfile } from '@/types';

export default function ProfileScreen() {
  const router = useRouter();
  const memberRef = useOnboardingStore((state) => state.memberRef);
  const displayName = useOnboardingStore((state) => state.displayName);
  const birthYear = useOnboardingStore((state) => state.birthYear);
  const storedProfile = useOnboardingStore((state) => state.profile);
  const setProfile = useOnboardingStore((state) => state.setProfile);
  const setScreeningDecision = useOnboardingStore((state) => state.setScreeningDecision);

  const [draft, setDraft] = useState<PatientProfile>(storedProfile);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const update = (patch: Partial<PatientProfile>) => {
    setDraft((current) => ({ ...current, ...patch }));
  };

  const nextProfile = (): PatientProfile => ({
    ...draft,
    displayName,
    birthYear,
  });

  const submit = async (offline = false) => {
    const profile = nextProfile();
    setProfile(profile);
    setError(null);

    if (offline || !memberRef) {
      router.push('/(onboarding)/permissions');
      return;
    }

    setSaving(true);
    try {
      const saved = await saveProfile(memberRef, profile);
      setScreeningDecision(saved?.screening_decision ?? null);
      const auth = useAuthStore.getState();
      if (auth.token) {
        await auth.saveState({ onboarding_step: 'profile', profile });
        const authState = useAuthStore.getState();
        if (authState.status === 'error') {
          throw new Error(
            authState.error ?? 'Impossible de synchroniser votre profil.',
          );
        }
      }
      router.push('/(onboarding)/permissions');
    } catch (failure) {
      setError(friendlyError(failure));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Screen>
      <ProgressHeader
        step={2}
        total={4}
        title="Votre profil"
        subtitle="Léa s’en sert pour vous poser de meilleures questions. Rien n’est obligatoire."
        onBack={() => router.back()}
      />

      <Card sunken style={styles.accountCard}>
        <Text style={styles.accountName}>{displayName}</Text>
        <Text style={styles.accountMeta}>
          Né(e) en {birthYear} · {memberRef}
        </Text>
      </Card>

      <ProfileFields value={draft} onChange={update} />

      {error ? <Notice message={error} /> : null}

      <Text style={styles.note}>
        Ces informations restent dans votre dossier. Elles ne sont pas partagées
        avec vos proches.
      </Text>

      <View style={styles.actions}>
        <Button
          label="Continuer"
          onPress={() => submit(false)}
          loading={saving}
          accessibilityHint="Enregistre le profil puis demande les permissions"
        />
        {error ? (
          <Button
            label="Continuer hors ligne"
            variant="secondary"
            onPress={() => submit(true)}
            accessibilityHint="Enregistre le profil sur cet appareil uniquement"
          />
        ) : null}
        <TextButton label="Passer cette étape" onPress={() => submit(true)} />
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  accountCard: {
    marginBottom: spacing.md,
    gap: 2,
  },
  accountName: {
    fontSize: 18,
    fontWeight: '700',
    color: colors.ink,
  },
  accountMeta: {
    ...typography.meta,
    color: colors.inkSecondary,
  },
  note: {
    fontSize: 14,
    lineHeight: 20,
    color: colors.inkTertiary,
    marginTop: spacing.sm,
  },
  actions: {
    marginTop: spacing.md,
    gap: spacing.xs,
  },
});
