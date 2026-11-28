import { useCallback, useEffect, useRef, useState, type ComponentRef } from 'react';
import { useRouter } from 'expo-router';
import {
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Card } from '@/components/ui/Card';
import { Pill, type PillTone } from '@/components/ui/Pill';
import {
  canRecognize,
  listenOnce,
  playWav,
  recordWav,
  speak,
  stopSpeaking,
  type WavRecorder,
} from '@/services/speech';
import {
  fetchGpuHealth,
  fetchVoiceHealth,
  gpuVoiceReady,
  sendVoiceTurn,
  synthesizeSpeech,
  transcribeWav,
  voiceReady,
  type GpuHealth,
  type VoiceHealth,
} from '@/services/voice';
import { colors, layout, radius, spacing, typography } from '@/theme/tokens';

const GREETING =
  "Hello, this is Léa, your follow-up nurse. How are you feeling today?";

const SCENARIOS = [
  { label: 'Médicament', text: 'What time is my evening medicine?' },
  { label: 'Rappeler ma fille', text: 'Could my daughter call me?' },
  { label: 'Urgence', text: 'I have a fever and I can barely breathe.' },
];

type Speaker = 'patient' | 'lea' | 'system';
type CallStatus = 'idle' | 'listening' | 'thinking' | 'speaking';

interface Line {
  id: number;
  speaker: Speaker;
  text: string;
  meta?: string;
}

const STATUS: Record<CallStatus, { label: string; tone: PillTone }> = {
  idle: { label: 'Prête', tone: 'ok' },
  listening: { label: 'J’écoute', tone: 'warn' },
  thinking: { label: 'Réfléchit', tone: 'warn' },
  speaking: { label: 'Parle', tone: 'ok' },
};

export default function CallScreen() {
  const router = useRouter();
  const [lines, setLines] = useState<Line[]>([
    { id: 0, speaker: 'lea', text: GREETING, meta: 'salutation' },
  ]);
  const [status, setStatus] = useState<CallStatus>('idle');
  const [draft, setDraft] = useState('');
  const [heard, setHeard] = useState('');
  const [health, setHealth] = useState<VoiceHealth | null>(null);
  const [gpuHealth, setGpuHealth] = useState<GpuHealth | null>(null);

  const nextId = useRef(1);
  const thinkingRef = useRef(false);
  const listeningRef = useRef<{ stop: () => void } | null>(null);
  const recordingRef = useRef<WavRecorder | null>(null);
  const playbackRef = useRef<{ stop: () => void } | null>(null);
  const transcriptRef = useRef<ComponentRef<typeof ScrollView> | null>(null);
  const ready = voiceReady();

  const push = useCallback((speaker: Speaker, text: string, meta?: string) => {
    const id = nextId.current;
    nextId.current += 1;
    setLines((current) => [...current, { id, speaker, text, meta }]);
  }, []);

  useEffect(() => {
    let alive = true;
    void fetchVoiceHealth().then((result) => {
      if (alive) setHealth(result);
    });
    void fetchGpuHealth().then((result) => {
      if (alive) setGpuHealth(result);
    });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => speak(GREETING, 'en'), 400);
    return () => {
      clearTimeout(timer);
      stopSpeaking();
      listeningRef.current?.stop();
      playbackRef.current?.stop();
      const recorder = recordingRef.current;
      recordingRef.current = null;
      if (recorder) void recorder.stop().catch(() => undefined);
    };
  }, []);

  const send = useCallback(
    async (raw: string) => {
      const text = raw.trim();
      if (!text || thinkingRef.current) return;
      thinkingRef.current = true;
      stopSpeaking();
      listeningRef.current?.stop();
      listeningRef.current = null;
      setHeard('');
      push('patient', text);
      setStatus('thinking');

      try {
        const turn = await sendVoiceTurn(text);
        push('lea', turn.reply, `${turn.model} · ${turn.route.replaceAll('_', ' ')}`);
        if (turn.actions.length > 0) {
          const recipients = turn.actions
            .map((action) =>
              action.recipient_role === 'family_member'
                ? `proche (${action.recipient})`
                : `soignant (${action.recipient})`,
            )
            .join(', ');
          push('system', `Action simulée : ${recipients}. Aucun message réel n’est envoyé.`);
        }
        setStatus('speaking');
        if (gpuVoiceReady()) {
          try {
            const wav = await synthesizeSpeech(turn.reply);
            const playback = playWav(wav, () => setStatus('idle'));
            if (playback) {
              playbackRef.current = playback;
            } else {
              setStatus('idle');
            }
          } catch {
            const started = speak(turn.reply, turn.language, () => setStatus('idle'));
            if (!started) setStatus('idle');
          }
        } else {
          const started = speak(turn.reply, turn.language, () => setStatus('idle'));
          if (!started) setStatus('idle');
        }
      } catch (error) {
        const detail = error instanceof Error ? error.message : 'Erreur inattendue.';
        push('system', detail);
        setStatus('idle');
      } finally {
        thinkingRef.current = false;
      }
    },
    [push],
  );

  const toggleListening = useCallback(async () => {
    if (status === 'listening') {
      const recorder = recordingRef.current;
      if (recorder) {
        recordingRef.current = null;
        setStatus('thinking');
        try {
          const wav = await recorder.stop();
          const text = await transcribeWav(wav, 'fr');
          if (text) {
            await send(text);
          } else {
            push('system', 'Je n’ai pas entendu. Parlez un peu plus fort.');
            setStatus('idle');
          }
        } catch (error) {
          push(
            'system',
            error instanceof Error ? error.message : 'Transcription Moshi impossible.',
          );
          setStatus('idle');
        }
        return;
      }
      listeningRef.current?.stop();
      listeningRef.current = null;
      setStatus('idle');
      return;
    }
    if (!ready) return;
    stopSpeaking();
    playbackRef.current?.stop();
    playbackRef.current = null;
    if (gpuVoiceReady()) {
      try {
        const recorder = await recordWav();
        if (!recorder) {
          push('system', 'Le micro n’a pas pu démarrer.');
          return;
        }
        recordingRef.current = recorder;
        setHeard('');
        setStatus('listening');
      } catch {
        push('system', 'Autorisez le micro dans le navigateur, puis réessayez.');
      }
      return;
    }
    if (!canRecognize()) {
      push('system', 'La reconnaissance vocale n’est pas disponible ici. Utilisez le texte ou un scénario.');
      return;
    }
    setHeard('');
    setStatus('listening');
    listeningRef.current = listenOnce(
      {
        onPartial: (text) => setHeard(text),
        onFinal: (text) => {
          listeningRef.current = null;
          setHeard('');
          void send(text);
        },
        onError: (message) => {
          push('system', message);
          setStatus('idle');
        },
        onEnd: () => {
          listeningRef.current = null;
          setStatus((current) => (current === 'listening' ? 'idle' : current));
        },
      },
      'en',
    );
  }, [push, ready, send, status]);

  const submitDraft = () => {
    if (!draft.trim()) return;
    const text = draft;
    setDraft('');
    void send(text);
  };

  const hangUp = () => {
    stopSpeaking();
    playbackRef.current?.stop();
    playbackRef.current = null;
    listeningRef.current?.stop();
    listeningRef.current = null;
    const recorder = recordingRef.current;
    recordingRef.current = null;
    if (recorder) void recorder.stop().catch(() => undefined);
    if (router.canGoBack()) router.back();
    else router.replace('/');
  };

  const busy = status === 'thinking';
  const statusPill = STATUS[status];

  return (
    <SafeAreaView style={styles.safe} edges={['top', 'bottom']}>
      <KeyboardAvoidingView
        style={styles.flex}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
      >
        <View style={styles.shell}>
          <View style={styles.header}>
            <View style={styles.headerTop}>
              <View style={styles.agentIdentity}>
                <View style={styles.avatar}>
                  <Text style={styles.avatarLetter}>L</Text>
                </View>
                <View style={styles.flex}>
                  <Text style={styles.agentName}>Léa</Text>
                  <Text style={styles.agentRole}>Appel de suivi</Text>
                </View>
              </View>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="Raccrocher"
                onPress={hangUp}
                style={({ pressed }) => [styles.hangUp, pressed ? styles.pressed : null]}
              >
                <Text style={styles.hangUpText}>Raccrocher</Text>
              </Pressable>
            </View>

            <View style={styles.badges}>
              <Pill label={statusPill.label} tone={statusPill.tone} />
              <Pill
                label={
                  health
                    ? health.model_mode === 'hosted'
                      ? `Claude · ${health.model}`
                      : 'Règles locales'
                    : 'Serveur inconnu'
                }
                tone={health?.model_mode === 'hosted' ? 'ok' : 'neutral'}
              />
              <Pill
                label={
                  gpuHealth
                    ? gpuHealth.stt_warm && gpuHealth.tts_warm
                      ? 'Moshi STT/TTS'
                      : 'Moshi démarre'
                    : 'Moshi hors ligne'
                }
                tone={gpuHealth?.stt_warm && gpuHealth.tts_warm ? 'ok' : 'neutral'}
              />
              <Text style={styles.dryRun}>Démo · aucun message réel</Text>
            </View>

            {!ready ? (
              <Card sunken style={styles.warning}>
                <Text style={styles.warningTitle}>Service vocal non configuré</Text>
                <Text style={styles.warningText}>
                  Définissez EXPO_PUBLIC_API_URL, EXPO_PUBLIC_VOICE_DEMO_TOKEN et
                  EXPO_PUBLIC_VOICE_URL, puis relancez le backend.
                </Text>
              </Card>
            ) : null}
          </View>

          <ScrollView
            ref={transcriptRef}
            style={styles.transcript}
            contentContainerStyle={styles.transcriptContent}
            keyboardShouldPersistTaps="handled"
            showsVerticalScrollIndicator={false}
            onContentSizeChange={() =>
              transcriptRef.current?.scrollToEnd({ animated: true })
            }
          >
            {lines.map((line) =>
              line.speaker === 'system' ? (
                <Text key={line.id} style={styles.system}>
                  {line.text}
                </Text>
              ) : (
                <View
                  key={line.id}
                  style={[
                    styles.bubbleRow,
                    line.speaker === 'patient' ? styles.rowRight : styles.rowLeft,
                  ]}
                >
                  <View
                    style={[
                      styles.bubble,
                      line.speaker === 'patient' ? styles.patientBubble : styles.leaBubble,
                    ]}
                  >
                    <Text
                      style={[
                        styles.bubbleText,
                        line.speaker === 'patient' ? styles.patientText : styles.leaText,
                      ]}
                    >
                      {line.text}
                    </Text>
                    {line.meta && line.speaker === 'lea' ? (
                      <Text style={styles.bubbleMeta}>{line.meta}</Text>
                    ) : null}
                  </View>
                </View>
              ),
            )}

            {status === 'listening' ? (
              <View style={[styles.bubbleRow, styles.rowRight]}>
                <View style={[styles.bubble, styles.patientBubble, styles.interim]}>
                  <Text style={[styles.bubbleText, styles.patientText]}>
                    {heard || 'Parlez maintenant…'}
                  </Text>
                </View>
              </View>
            ) : null}
          </ScrollView>

          <View style={styles.composer}>
            <ScrollView
              horizontal
              showsHorizontalScrollIndicator={false}
              contentContainerStyle={styles.scenarios}
            >
              {SCENARIOS.map((scenario) => (
                <Pressable
                  key={scenario.label}
                  accessibilityRole="button"
                  accessibilityLabel={`Scénario ${scenario.label}`}
                  disabled={!ready || busy}
                  onPress={() => void send(scenario.text)}
                  style={({ pressed }) => [
                    styles.chip,
                    pressed ? styles.pressed : null,
                    !ready || busy ? styles.disabled : null,
                  ]}
                >
                  <Text style={styles.chipText}>{scenario.label}</Text>
                </Pressable>
              ))}
            </ScrollView>

            <Pressable
              accessibilityRole="button"
              accessibilityLabel={status === 'listening' ? 'Arrêter d’écouter' : 'Parler'}
              disabled={!ready}
              onPress={toggleListening}
              style={({ pressed }) => [
                styles.mic,
                status === 'listening' ? styles.micListening : null,
                pressed ? styles.pressed : null,
                !ready ? styles.disabled : null,
              ]}
            >
              <Text style={styles.micLabel}>{status === 'listening' ? 'Stop' : 'Parler'}</Text>
            </Pressable>

            <View style={styles.inputRow}>
              <TextInput
                value={draft}
                onChangeText={setDraft}
                onSubmitEditing={submitDraft}
                placeholder="Écrire un message…"
                placeholderTextColor={colors.inkTertiary}
                style={styles.input}
                editable={ready && !busy}
                returnKeyType="send"
                accessibilityLabel="Message pour Léa"
              />
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="Envoyer le message"
                disabled={!ready || busy || draft.trim().length === 0}
                onPress={submitDraft}
                style={({ pressed }) => [
                  styles.send,
                  pressed ? styles.pressed : null,
                  !ready || busy || draft.trim().length === 0 ? styles.disabled : null,
                ]}
              >
                <Text style={styles.sendText}>Envoyer</Text>
              </Pressable>
            </View>

            <Text style={styles.hint}>
              {status === 'thinking'
                ? 'Léa réfléchit…'
                : status === 'listening'
                  ? 'Parlez, puis marquez une pause.'
                  : 'Appuyez sur Parler, ou choisissez un scénario.'}
            </Text>
          </View>
        </View>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: {
    flex: 1,
    backgroundColor: colors.ground,
  },
  flex: { flex: 1 },
  shell: {
    flex: 1,
    width: '100%',
    maxWidth: 620,
    alignSelf: 'center',
  },
  header: {
    paddingHorizontal: layout.screenPadding,
    paddingTop: spacing.xs,
    paddingBottom: spacing.sm,
    gap: spacing.xs,
  },
  headerTop: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.sm,
  },
  agentIdentity: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.sm,
    flex: 1,
  },
  avatar: {
    width: 52,
    height: 52,
    borderRadius: 26,
    backgroundColor: colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
  },
  avatarLetter: {
    fontSize: 22,
    fontWeight: '700',
    color: colors.onPrimary,
  },
  agentName: {
    fontSize: 20,
    fontWeight: '700',
    color: colors.ink,
  },
  agentRole: {
    fontSize: 13,
    color: colors.inkSecondary,
  },
  hangUp: {
    paddingHorizontal: spacing.sm,
    paddingVertical: spacing.xs,
    borderRadius: radius.pill,
    backgroundColor: colors.badgeAlertBg,
  },
  hangUpText: {
    fontSize: 13,
    fontWeight: '600',
    color: colors.badgeAlertFg,
  },
  badges: {
    flexDirection: 'row',
    alignItems: 'center',
    flexWrap: 'wrap',
    gap: spacing.xs,
  },
  dryRun: {
    fontSize: 11,
    color: colors.inkTertiary,
  },
  warning: {
    marginTop: spacing.xs,
  },
  warningTitle: {
    fontSize: 14,
    fontWeight: '700',
    color: colors.badgeAlertFg,
  },
  warningText: {
    fontSize: 13,
    lineHeight: 18,
    color: colors.inkSecondary,
    marginTop: 2,
  },
  transcript: {
    flex: 1,
  },
  transcriptContent: {
    paddingHorizontal: layout.screenPadding,
    paddingVertical: spacing.sm,
    gap: spacing.xs,
  },
  bubbleRow: {
    flexDirection: 'row',
  },
  rowLeft: {
    justifyContent: 'flex-start',
  },
  rowRight: {
    justifyContent: 'flex-end',
  },
  bubble: {
    maxWidth: '86%',
    borderRadius: radius.card,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.sm,
  },
  leaBubble: {
    backgroundColor: colors.surface,
  },
  patientBubble: {
    backgroundColor: colors.primary,
  },
  bubbleText: {
    fontSize: 17,
    lineHeight: 24,
  },
  leaText: {
    color: colors.ink,
  },
  patientText: {
    color: colors.onPrimary,
  },
  bubbleMeta: {
    fontSize: 11,
    color: colors.inkTertiary,
    marginTop: spacing.xxs,
  },
  interim: {
    opacity: 0.7,
  },
  system: {
    alignSelf: 'center',
    textAlign: 'center',
    fontSize: 12,
    lineHeight: 17,
    color: colors.inkSecondary,
    paddingHorizontal: spacing.md,
  },
  composer: {
    paddingHorizontal: layout.screenPadding,
    paddingTop: spacing.xs,
    paddingBottom: spacing.sm,
    gap: spacing.xs,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.border,
    backgroundColor: colors.ground,
  },
  scenarios: {
    gap: spacing.xs,
    paddingVertical: 2,
  },
  chip: {
    borderRadius: radius.pill,
    backgroundColor: colors.surfaceSunken,
    paddingHorizontal: spacing.sm,
    paddingVertical: spacing.xs,
  },
  chipText: {
    fontSize: 13,
    fontWeight: '600',
    color: colors.ink,
  },
  mic: {
    minHeight: 64,
    borderRadius: radius.small,
    backgroundColor: colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
  },
  micListening: {
    backgroundColor: colors.badgeAlertFg,
  },
  micLabel: {
    ...typography.button,
    fontSize: 20,
    color: colors.onPrimary,
  },
  inputRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.xs,
  },
  input: {
    flex: 1,
    minHeight: 48,
    borderRadius: radius.small,
    backgroundColor: colors.surface,
    paddingHorizontal: spacing.sm,
    fontSize: 16,
    color: colors.ink,
  },
  send: {
    minHeight: 48,
    paddingHorizontal: spacing.md,
    borderRadius: radius.small,
    backgroundColor: colors.surfaceSunken,
    alignItems: 'center',
    justifyContent: 'center',
  },
  sendText: {
    fontSize: 15,
    fontWeight: '600',
    color: colors.ink,
  },
  hint: {
    textAlign: 'center',
    fontSize: 12,
    color: colors.inkTertiary,
  },
  pressed: {
    opacity: 0.82,
  },
  disabled: {
    opacity: 0.45,
  },
});
