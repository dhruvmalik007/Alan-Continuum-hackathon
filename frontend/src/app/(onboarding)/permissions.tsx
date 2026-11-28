import { useEffect, useState } from 'react';
import { useRouter } from 'expo-router';
import { ActivityIndicator, AppState, StyleSheet, Text, View } from 'react-native';

import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Notice } from '@/components/ui/Info';
import { Pill, type PillTone } from '@/components/ui/Pill';
import { Screen } from '@/components/ui/Screen';
import { TextButton } from '@/components/ui/TextButton';
import { ProgressHeader } from '@/features/onboarding/ProgressHeader';
import {
  openAppSettings,
  readMicrophonePermission,
  readNotificationPermission,
  requestMicrophonePermission,
  requestNotificationPermission,
} from '@/services/permissions';
import { useOnboardingStore } from '@/stores/onboarding';
import { colors, spacing, typography } from '@/theme/tokens';
import type { PermissionState } from '@/types';

const STATUS: Record<PermissionState, { label: string; tone: PillTone }> = {
  granted: { label: 'Autorisé', tone: 'ok' },
  denied: { label: 'Bloqué', tone: 'alert' },
  unknown: { label: 'À autoriser', tone: 'warn' },
  unavailable: { label: 'Non requis', tone: 'neutral' },
};

export default function PermissionsScreen() {
  const router = useRouter();
  const storedMicrophone = useOnboardingStore((state) => state.permissions.microphone);
  const storedNotifications = useOnboardingStore((state) => state.permissions.notifications);
  const setPermission = useOnboardingStore((state) => state.setPermission);

  const [microphone, setMicrophone] = useState<PermissionState>(storedMicrophone);
  const [notifications, setNotifications] = useState<PermissionState>(storedNotifications);
  const [working, setWorking] = useState<'microphone' | 'notifications' | null>(null);

  useEffect(() => {
    let cancelled = false;

    const refresh = async () => {
      const [mic, notif] = await Promise.all([
        readMicrophonePermission(),
        readNotificationPermission(),
      ]);
      if (cancelled) return;
      setMicrophone(mic);
      setNotifications(notif);
      setPermission('microphone', mic);
      setPermission('notifications', notif);
    };

    void refresh();
    const subscription = AppState.addEventListener('change', (state) => {
      if (state === 'active') void refresh();
    });

    return () => {
      cancelled = true;
      subscription.remove();
    };
  }, [setPermission]);

  const askMicrophone = async () => {
    if (microphone === 'denied') {
      await openAppSettings();
      return;
    }
    setWorking('microphone');
    const next = await requestMicrophonePermission();
    setMicrophone(next);
    setPermission('microphone', next);
    setWorking(null);
  };

  const askNotifications = async () => {
    if (notifications === 'denied') {
      await openAppSettings();
      return;
    }
    setWorking('notifications');
    const next = await requestNotificationPermission();
    setNotifications(next);
    setPermission('notifications', next);
    setWorking(null);
  };

  const canContinue = microphone === 'granted' || microphone === 'unavailable';
  const micStatus = STATUS[microphone];
  const notificationStatus = STATUS[notifications];

  return (
    <Screen>
      <ProgressHeader
        step={3}
        total={4}
        title="Deux autorisations"
        subtitle="Le micro est indispensable pour l’appel. Les notifications sont facultatives."
        onBack={() => router.back()}
      />

      <View style={styles.stack}>
        <Card>
          <View style={styles.cardHeader}>
            <View style={styles.flex}>
              <Text style={styles.cardTitle}>Microphone</Text>
              <Text style={styles.cardMeta}>
                Sans micro, Léa ne peut pas vous entendre pendant l’appel.
              </Text>
            </View>
            <Pill label={micStatus.label} tone={micStatus.tone} />
          </View>

          {microphone === 'granted' ? (
            <Text style={styles.confirmed}>Le micro est autorisé.</Text>
          ) : (
            <Button
              label={
                microphone === 'denied'
                  ? 'Ouvrir les réglages'
                  : microphone === 'unavailable'
                    ? 'Demandé sur téléphone'
                    : 'Autoriser le micro'
              }
              variant="secondary"
              onPress={askMicrophone}
              disabled={microphone === 'unavailable'}
              loading={working === 'microphone'}
            />
          )}
        </Card>

        <Card>
          <View style={styles.cardHeader}>
            <View style={styles.flex}>
              <Text style={styles.cardTitle}>Notifications</Text>
              <Text style={styles.cardMeta}>
                Pour les rappels d’appel et les nouvelles de votre suivi.
              </Text>
            </View>
            <Pill label={notificationStatus.label} tone={notificationStatus.tone} />
          </View>

          {notifications === 'granted' ? (
            <Text style={styles.confirmed}>Les notifications sont autorisées.</Text>
          ) : (
            <Button
              label={
                notifications === 'denied'
                  ? 'Ouvrir les réglages'
                  : 'Autoriser les notifications'
              }
              variant="secondary"
              onPress={askNotifications}
              loading={working === 'notifications'}
            />
          )}
        </Card>
      </View>

      {microphone === 'denied' ? (
        <Notice
          message="Le micro est bloqué. Ouvrez les réglages du téléphone, autorisez le micro pour Léa, puis revenez ici."
          tone="alert"
        />
      ) : null}

      {microphone === 'unavailable' ? (
        <Notice
          tone="warn"
          message="Sur le web, le micro n’est pas demandé. Le parcours continue en démonstration ; sur téléphone, cette étape est obligatoire."
        />
      ) : null}

      <View style={styles.actions}>
        <Button
          label="Continuer"
          onPress={() => router.push('/(onboarding)/relative')}
          disabled={!canContinue}
          accessibilityHint={
            canContinue
              ? 'Passe à l’invitation du proche'
              : 'Autorisez le micro pour continuer'
          }
        />
        {microphone === 'denied' ? (
          <TextButton label="J’ai autorisé le micro, réessayer" onPress={askMicrophone} />
        ) : null}
        <Text style={styles.note}>
          Vous pourrez modifier ces autorisations plus tard dans les réglages du
          téléphone.
        </Text>
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  stack: {
    gap: spacing.sm,
    marginBottom: spacing.md,
  },
  cardHeader: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.sm,
    marginBottom: spacing.sm,
  },
  flex: {
    flex: 1,
  },
  cardTitle: {
    ...typography.cardTitle,
    color: colors.ink,
  },
  cardMeta: {
    fontSize: 14,
    lineHeight: 20,
    color: colors.inkSecondary,
    marginTop: 2,
  },
  confirmed: {
    fontSize: 14,
    color: colors.badgeOkFg,
    fontWeight: '600',
  },
  actions: {
    gap: spacing.sm,
    marginTop: spacing.xs,
  },
  note: {
    ...typography.meta,
    lineHeight: 18,
    color: colors.inkTertiary,
    textAlign: 'center',
  },
});
