import { useState } from 'react';
import { useRouter } from 'expo-router';
import { StyleSheet, Text, View } from 'react-native';

import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Notice } from '@/components/ui/Info';
import { Screen } from '@/components/ui/Screen';
import { TextButton } from '@/components/ui/TextButton';
import { ProfileFields } from '@/features/onboarding/ProfileFields';
import { saveProfile, friendlyError } from '@/services/api';
import { useOnboardingStore } from '@/stores/onboarding';
import { colors, spacing, typography } from '@/theme/tokens';
import type { PatientProfile } from '@/types';

export default function EditProfileScreen() {
  const router = useRouter();
  const memberRef = useOnboardingStore((state) => state.memberRef);
  const displayName = useOnboardingStore((state) => state.displayName);
  const birthYear = useOnboardingStore((state) => state.birthYear);
  const storedProfile = useOnboardingStore((state) => state.profile);
  const setProfile = useOnboardingStore((state) => state.setProfile);

  const [draft, setDraft] = useState<PatientProfile>(storedProfile);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const update = (patch: Partial<PatientProfile>) => {
    setDraft((current) => ({ ...current, ...patch }));
  };

  const save = async () => {
    const profile = { ...draft, displayName, birthYear };
    setProfile(profile);
    setNotice(null);

    if (!memberRef) {
      router.back();
      return;
    }

    setSaving(true);
    try {
      await saveProfile(memberRef, profile);
      router.back();
    } catch (failure) {
      setNotice(
        `Enregistré sur cet appareil. Le serveur n’a pas répondu : ${friendlyError(failure)}`,
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <Screen>
      <View style={styles.header}>
        <TextButton label="‹ Retour" onPress={() => router.back()} align="left" />
        <Text style={styles.title}>Votre profil</Text>
        <Text style={styles.subtitle}>
          Ces informations restent dans votre dossier. Elles ne sont pas partagées
          avec vos proches.
        </Text>
      </View>

      <Card sunken style={styles.accountCard}>
        <Text style={styles.accountName}>{displayName}</Text>
        <Text style={styles.accountMeta}>
          Né(e) en {birthYear} · {memberRef}
        </Text>
      </Card>

      <ProfileFields value={draft} onChange={update} />

      {notice ? <Notice tone="warn" message={notice} /> : null}

      <View style={styles.actions}>
        <Button
          label="Enregistrer"
          onPress={save}
          loading={saving}
          accessibilityHint="Enregistre les modifications du profil"
        />
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  header: {
    paddingTop: spacing.sm,
    paddingBottom: spacing.md,
    gap: spacing.xxs,
  },
  title: {
    ...typography.title,
    color: colors.ink,
  },
  subtitle: {
    fontSize: 15,
    lineHeight: 21,
    color: colors.inkSecondary,
  },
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
  actions: {
    marginTop: spacing.md,
  },
});
