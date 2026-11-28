import { useState } from 'react';
import { useRouter } from 'expo-router';
import { StyleSheet, Text } from 'react-native';

import { Button } from '@/components/ui/Button';
import { Field } from '@/components/ui/Field';
import { Notice } from '@/components/ui/Info';
import { Screen } from '@/components/ui/Screen';
import { ProgressHeader } from '@/features/onboarding/ProgressHeader';
import { validateAccount } from '@/features/onboarding/validation';
import { DEMO_MODE, checkMember, friendlyError } from '@/services/api';
import { memberRef } from '@/services/member';
import { useOnboardingStore } from '@/stores/onboarding';
import { useAuthStore } from '@/stores/auth';
import { colors, spacing, typography } from '@/theme/tokens';

export default function AccountScreen() {
  const router = useRouter();
  const storedName = useOnboardingStore((state) => state.displayName);
  const storedYear = useOnboardingStore((state) => state.birthYear);
  const setAccount = useOnboardingStore((state) => state.setAccount);

  const [name, setName] = useState(storedName);
  const [birthYear, setBirthYear] = useState(storedYear);
  const [nameError, setNameError] = useState<string | undefined>();
  const [yearError, setYearError] = useState<string | undefined>();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    const validation = validateAccount(name, birthYear);
    setNameError(validation.nameError);
    setYearError(validation.birthYearError);
    if (!validation.ok) return;

    const reference = memberRef(name, birthYear);
    setBusy(true);
    setError(null);
    try {
      await checkMember(reference);
      const auth = useAuthStore.getState();
      if (auth.token) {
        await auth.syncMember(reference, name.trim());
        const authState = useAuthStore.getState();
        if (authState.status === 'error') {
          throw new Error(
            authState.error ?? 'Impossible de lier le profil à votre compte.',
          );
        }
      }
      setAccount({
        displayName: name.trim(),
        birthYear: birthYear.trim(),
        memberRef: reference,
      });
      router.push('/(onboarding)/profile');
    } catch (failure) {
      setError(friendlyError(failure));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Screen>
      <ProgressHeader
        step={1}
        total={4}
        title="Pour commencer"
        subtitle="Deux informations suffisent. Aucun mot de passe."
        onBack={() => router.back()}
      />

      <Field
        label="Votre nom"
        value={name}
        onChangeText={setName}
        placeholder="Jeanne Dupont"
        autoCapitalize="words"
        autoComplete="name"
        textContentType="name"
        error={nameError}
        returnKeyType="next"
      />
      <Field
        label="Année de naissance"
        value={birthYear}
        onChangeText={(value) => setBirthYear(value.replace(/\D/g, '').slice(0, 4))}
        placeholder="1942"
        keyboardType="number-pad"
        maxLength={4}
        error={yearError}
        returnKeyType="done"
        onSubmitEditing={submit}
      />

      {error ? <Notice message={error} /> : null}

      <Text style={styles.privacy}>
        Votre nom et votre année de naissance créent une référence de dossier
        stable sur cet appareil. Aucun mot de passe n’est demandé.
      </Text>

      {DEMO_MODE ? (
        <Notice
          tone="warn"
          message="Mode démo : aucun serveur n’est configuré. Le parcours fonctionne entièrement sur l’appareil."
        />
      ) : null}

      <Button
        label="Continuer"
        onPress={submit}
        loading={busy}
        accessibilityHint="Vérifie la connexion puis passe au profil de santé"
      />

      <Text style={styles.legal}>
        Léa ne remplace pas un médecin. En cas d’urgence, appelez le 15.
      </Text>
    </Screen>
  );
}

const styles = StyleSheet.create({
  privacy: {
    fontSize: 14,
    lineHeight: 20,
    color: colors.inkSecondary,
    marginTop: spacing.sm,
  },
  legal: {
    ...typography.meta,
    lineHeight: 18,
    color: colors.inkTertiary,
    textAlign: 'center',
    marginTop: spacing.sm,
  },
});
