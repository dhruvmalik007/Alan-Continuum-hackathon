import { useEffect, useRef, useState } from 'react';
import { Redirect, useRouter } from 'expo-router';
import * as Clipboard from 'expo-clipboard';
import * as Linking from 'expo-linking';
import { ActivityIndicator, StyleSheet, Text, View } from 'react-native';

import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Notice } from '@/components/ui/Info';
import { Screen } from '@/components/ui/Screen';
import { TextButton } from '@/components/ui/TextButton';
import { ProgressHeader } from '@/features/onboarding/ProgressHeader';
import { ApiError, DEMO_MODE, createPairing, friendlyError } from '@/services/api';
import { demoPairingCode, telegramDeepLink } from '@/services/pairing';
import { useOnboardingStore } from '@/stores/onboarding';
import { colors, spacing, typography } from '@/theme/tokens';
import type { Pairing } from '@/types';

export default function RelativeScreen() {
  const router = useRouter();
  const memberRef = useOnboardingStore((state) => state.memberRef);
  const displayName = useOnboardingStore((state) => state.displayName);
  const storedPairing = useOnboardingStore((state) => state.pairing);
  const setStoredPairing = useOnboardingStore((state) => state.setPairing);
  const complete = useOnboardingStore((state) => state.complete);

  const [pairing, setPairing] = useState<Pairing | null>(storedPairing);
  const [loading, setLoading] = useState(storedPairing === null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const copyTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (!memberRef || storedPairing) {
      setLoading(false);
      return;
    }

    let cancelled = false;

    const create = async () => {
      try {
        const created = await createPairing(memberRef, displayName);
        if (cancelled) return;
        setPairing(created);
        setStoredPairing(created);
      } catch (failure) {
        if (cancelled) return;
        const code = demoPairingCode(memberRef);
        const fallback: Pairing = {
          code,
          deepLink: telegramDeepLink(code),
          paired: false,
          configured: false,
          detail: 'Code généré sur cet appareil, hors ligne.',
        };
        setPairing(fallback);
        setStoredPairing(fallback);
        // A missing demo pairing endpoint is expected while the backend route
        // is still being integrated; the local code is the intended fallback.
        if (!(failure instanceof ApiError && failure.status === 404)) {
          setError(friendlyError(failure));
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    };

    void create();
    return () => {
      cancelled = true;
    };
  }, [displayName, memberRef, setStoredPairing, storedPairing]);

  useEffect(
    () => () => {
      if (copyTimer.current) clearTimeout(copyTimer.current);
    },
    [],
  );

  if (!memberRef) {
    return <Redirect href="/(onboarding)/account" />;
  }

  const copyValue = pairing ? `/start ${pairing.code}` : '';

  const copy = async () => {
    if (!copyValue) return;
    try {
      await Clipboard.setStringAsync(copyValue);
      setCopied(true);
      if (copyTimer.current) clearTimeout(copyTimer.current);
      copyTimer.current = setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  const openTelegram = async () => {
    const url = pairing?.deepLink ?? (pairing ? telegramDeepLink(pairing.code) : null);
    if (!url) return;
    try {
      await Linking.openURL(url);
    } catch {
      setError('Impossible d’ouvrir Telegram sur cet appareil.');
    }
  };

  const finish = () => {
    complete();
    router.replace('/(app)/home');
  };

  return (
    <Screen>
      <ProgressHeader
        step={4}
        total={4}
        title="Votre proche"
        subtitle="Il ou elle sera informé(e) de votre suivi, et aussitôt en cas d’alerte."
        onBack={() => router.back()}
      />

      <Card style={styles.card}>
        {loading ? (
          <View style={styles.loading}>
            <ActivityIndicator color={colors.primary} />
            <Text style={styles.loadingLabel}>Préparation du code…</Text>
          </View>
        ) : pairing ? (
          <View style={styles.content}>
            <Text style={styles.instruction}>
              Demandez à votre proche d’envoyer ce code au robot Telegram. Rien ne
              lui est transmis avant qu’il ou elle ait accepté.
            </Text>

            <View style={styles.codeBox}>
              <Text style={styles.code} selectable>
                /start {pairing.code}
              </Text>
            </View>

            <Button
              label={copied ? 'Code copié' : 'Copier le code'}
              variant="secondary"
              onPress={copy}
              accessibilityHint="Copie la commande à envoyer au robot"
            />
            <Button
              label="Ouvrir Telegram"
              variant="secondary"
              onPress={openTelegram}
              disabled={!pairing.deepLink && !pairing.code}
            />

            {pairing.detail ? <Text style={styles.meta}>{pairing.detail}</Text> : null}
          </View>
        ) : (
          <Text style={styles.instruction}>
            Le code d’appairage n’est pas disponible. Vous pourrez l’inviter plus
            tard depuis votre dossier.
          </Text>
        )}
      </Card>

      {error ? (
        <Notice
          tone="warn"
          message={`${error} Un code local a été généré pour continuer.`}
        />
      ) : null}

      {DEMO_MODE ? (
        <Notice
          tone="warn"
          message="Mode démo : ce code est généré sur l’appareil, sans serveur."
        />
      ) : null}

      <Text style={styles.privacy}>
        Votre proche reçoit des alertes, jamais vos symptômes mot à mot. Vous
        pouvez retirer cet accès à tout moment.
      </Text>

      <View style={styles.actions}>
        <Button
          label="Terminer"
          onPress={finish}
          accessibilityHint="Termine l’installation et ouvre l’accueil"
        />
        <TextButton label="Plus tard" onPress={finish} />
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  card: {
    marginBottom: spacing.md,
  },
  content: {
    gap: spacing.sm,
  },
  loading: {
    minHeight: 180,
    alignItems: 'center',
    justifyContent: 'center',
    gap: spacing.sm,
  },
  loadingLabel: {
    fontSize: 14,
    color: colors.inkSecondary,
  },
  instruction: {
    fontSize: 15,
    lineHeight: 22,
    color: colors.inkSecondary,
  },
  codeBox: {
    backgroundColor: colors.surfaceSunken,
    borderRadius: 16,
    paddingVertical: spacing.md,
    paddingHorizontal: spacing.sm,
    alignItems: 'center',
  },
  code: {
    fontSize: 20,
    fontWeight: '700',
    letterSpacing: 0.5,
    color: colors.primary,
  },
  meta: {
    ...typography.meta,
    lineHeight: 17,
    color: colors.inkTertiary,
  },
  privacy: {
    fontSize: 14,
    lineHeight: 20,
    color: colors.inkTertiary,
    marginBottom: spacing.md,
  },
  actions: {
    gap: spacing.xs,
  },
});
