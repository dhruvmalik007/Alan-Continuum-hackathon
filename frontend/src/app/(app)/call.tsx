import { useRouter } from 'expo-router';
import { useEffect, useMemo } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { useStore } from 'zustand';

import { Card } from '@/components/ui/Card';
import { Screen } from '@/components/ui/Screen';
import { TextButton } from '@/components/ui/TextButton';
import { sendVoiceTurn } from '@/services/api';
import { createRecorder } from '@/services/recorder';
import { createSpeaker } from '@/services/speaker';
import { CALL_COPY, createCallStore, type CallStatus } from '@/stores/call';
import { useOnboardingStore } from '@/stores/onboarding';
import { colors, radius, spacing, typography } from '@/theme/tokens';

const COPY: Record<CallStatus, { line: string; button: string }> = {
  idle: { line: 'Appuyez sur le bouton, puis parlez.', button: 'Parler' },
  recording: { line: 'Je vous écoute. Appuyez quand vous avez fini.', button: 'J’ai fini' },
  sending: { line: 'Un instant, je vous réponds…', button: 'Un instant…' },
  speaking: { line: 'Léa vous répond. Appuyez pour reprendre la parole.', button: 'Parler' },
};

/**
 * The call with Léa. This screen only shows the state of `stores/call`: it
 * records, sends and plays. What is said back is decided by the server.
 */
export default function CallScreen() {
  const router = useRouter();
  const memberRef = useOnboardingStore((state) => state.memberRef);

  const call = useMemo(
    () =>
      createCallStore({
        recorder: createRecorder(),
        speaker: createSpeaker(),
        send: (wav) => sendVoiceTurn(memberRef, wav),
      }),
    [memberRef],
  );
  const status = useStore(call, (state) => state.status);
  const supported = useStore(call, (state) => state.supported);
  const heard = useStore(call, (state) => state.heard);
  const reply = useStore(call, (state) => state.reply);
  const error = useStore(call, (state) => state.error);

  // Leaving the screen ends the call: the microphone closes and Léa stops talking.
  useEffect(() => () => call.getState().hangUp(), [call]);

  const copy = COPY[status];
  const busy = status === 'sending';

  return (
    <Screen>
      <View style={styles.header}>
        <Text style={styles.title}>Léa</Text>
        <Text style={styles.status} accessibilityLiveRegion="polite">
          {supported ? copy.line : CALL_COPY.unsupported}
        </Text>
      </View>

      {supported ? (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={copy.button}
          accessibilityState={{ disabled: busy, busy }}
          disabled={busy}
          onPress={() => void call.getState().toggle()}
          style={({ pressed }) => [
            styles.talk,
            status === 'recording' ? styles.talkRecording : null,
            busy ? styles.talkBusy : null,
            pressed ? styles.pressed : null,
          ]}
        >
          <Text style={styles.talkLabel}>{copy.button}</Text>
        </Pressable>
      ) : null}

      {error ? (
        <View style={styles.alert} accessibilityRole="alert">
          <Text style={styles.alertText}>{error}</Text>
        </View>
      ) : null}

      {heard ? (
        <Card style={styles.card}>
          <Text style={styles.cardLabel}>Vous avez dit</Text>
          <Text style={styles.cardText}>{heard}</Text>
        </Card>
      ) : null}

      {reply ? (
        <Card style={styles.card}>
          <Text style={styles.cardLabel}>Léa</Text>
          <Text style={styles.cardText} accessibilityLiveRegion="polite">
            {reply}
          </Text>
        </Card>
      ) : null}

      <View style={styles.end}>
        <TextButton
          label="Terminer l’appel"
          onPress={() => (router.canGoBack() ? router.back() : router.replace('/(app)/home'))}
        />
      </View>

      <Text style={styles.footer}>Léa ne remplace pas un médecin. {CALL_COPY.emergency}</Text>
    </Screen>
  );
}

const TALK_SIZE = 176;

const styles = StyleSheet.create({
  header: {
    paddingTop: spacing.lg,
    paddingBottom: spacing.lg,
    alignItems: 'center',
  },
  title: {
    ...typography.title,
    color: colors.ink,
  },
  status: {
    ...typography.body,
    lineHeight: 24,
    color: colors.inkSecondary,
    textAlign: 'center',
    marginTop: spacing.xs,
  },
  talk: {
    alignSelf: 'center',
    width: TALK_SIZE,
    height: TALK_SIZE,
    borderRadius: TALK_SIZE / 2,
    backgroundColor: colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: spacing.lg,
  },
  talkRecording: {
    backgroundColor: colors.badgeAlertFg,
  },
  talkBusy: {
    backgroundColor: colors.inkTertiary,
  },
  talkLabel: {
    fontSize: 24,
    fontWeight: '700',
    color: colors.onPrimary,
    textAlign: 'center',
  },
  pressed: {
    opacity: 0.82,
  },
  alert: {
    backgroundColor: colors.badgeAlertBg,
    borderRadius: radius.small,
    padding: spacing.md,
    marginBottom: spacing.xs,
  },
  alertText: {
    ...typography.body,
    lineHeight: 24,
    color: colors.badgeAlertFg,
  },
  card: {
    marginTop: spacing.xs,
  },
  cardLabel: {
    ...typography.label,
    color: colors.inkSecondary,
    marginBottom: spacing.xxs,
  },
  cardText: {
    ...typography.body,
    lineHeight: 26,
    color: colors.ink,
  },
  end: {
    marginTop: spacing.lg,
  },
  footer: {
    ...typography.meta,
    lineHeight: 18,
    color: colors.inkTertiary,
    textAlign: 'center',
    marginTop: spacing.md,
    paddingBottom: spacing.md,
  },
});
