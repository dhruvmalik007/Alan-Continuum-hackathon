import { StyleSheet, Switch, Text, View } from 'react-native';

import { ChoiceRow, type Choice } from '@/components/ui/ChoiceRow';
import { Field } from '@/components/ui/Field';
import { joinList, splitList } from '@/features/onboarding/validation';
import { colors, radius, spacing, typography } from '@/theme/tokens';
import type { IndependenceStatus, LivesWith, Mobility, PatientProfile } from '@/types';

const MOBILITY: readonly Choice<Mobility>[] = [
  { value: 'seul', label: 'Seul(e)' },
  { value: 'aide', label: 'Avec aide' },
  { value: 'fauteuil', label: 'Fauteuil' },
];

const LIVES_WITH: readonly Choice<LivesWith>[] = [
  { value: 'seul', label: 'Seul(e)' },
  { value: 'famille', label: 'En famille' },
  { value: 'ehpad', label: 'En résidence' },
];

const INDEPENDENCE: readonly Choice<IndependenceStatus>[] = [
  { value: 'independent', label: 'Oui' },
  { value: 'not_independent', label: 'Non' },
];

interface ProfileFieldsProps {
  value: PatientProfile;
  onChange: (patch: Partial<PatientProfile>) => void;
}

export function ProfileFields({ value, onChange }: ProfileFieldsProps) {
  return (
    <View style={styles.stack}>
      <Field
        label="Quelle opération avez-vous eue ?"
        value={value.surgery}
        onChangeText={(surgery) => onChange({ surgery })}
        placeholder="Ex. prothèse de hanche"
        autoCapitalize="sentences"
        returnKeyType="next"
      />
      <Field
        label="Quand ?"
        value={value.surgeryDate}
        onChangeText={(surgeryDate) => onChange({ surgeryDate })}
        placeholder="Ex. 20 novembre"
        autoCapitalize="sentences"
        returnKeyType="next"
      />
      <Field
        label="Poids (kg)"
        value={value.weightKg}
        onChangeText={(weightKg) => onChange({ weightKg })}
        placeholder="Ex. 62"
        keyboardType="decimal-pad"
        returnKeyType="next"
      />

      <ChoiceRow
        label="Vous déplacez-vous ?"
        options={MOBILITY}
        selected={value.mobility}
        onSelect={(mobility) => onChange({ mobility })}
      />
      <ChoiceRow
        label="Vous vivez…"
        options={LIVES_WITH}
        selected={value.livesWith}
        onSelect={(livesWith) => onChange({ livesWith })}
      />
      <ChoiceRow
        label="Pour le suivi, pouvez-vous gérer seul(e) vos démarches ?"
        options={INDEPENDENCE}
        selected={(value.independenceStatus || '') as IndependenceStatus}
        onSelect={(independenceStatus) => onChange({ independenceStatus })}
      />

      <View style={styles.consentBlock}>
        <Text style={styles.consentHeading}>Votre accord</Text>
        <View style={styles.consentRow}>
          <View style={styles.consentCopy}>
            <Text style={styles.consentTitle}>Participer au suivi téléphonique</Text>
            <Text style={styles.consentMeta}>
              Léa peut vous appeler et prévenir vos proches autorisés.
            </Text>
          </View>
          <Switch
            accessibilityLabel="Participer au suivi téléphonique"
            value={value.participationConsent === true}
            onValueChange={(participationConsent) => onChange({ participationConsent })}
          />
        </View>
        <View style={styles.consentRow}>
          <View style={styles.consentCopy}>
            <Text style={styles.consentTitle}>Recevoir les notifications</Text>
            <Text style={styles.consentMeta}>
              Rappels de suivi et alertes sur votre téléphone.
            </Text>
          </View>
          <Switch
            accessibilityLabel="Recevoir les notifications"
            value={value.notificationConsent === true}
            onValueChange={(notificationConsent) => onChange({ notificationConsent })}
          />
        </View>
      </View>

      <Field
        label="Autres problèmes de santé"
        value={joinList(value.conditions)}
        onChangeText={(raw) => onChange({ conditions: splitList(raw) })}
        helper="Séparés par des virgules."
        autoCapitalize="sentences"
        returnKeyType="next"
      />
      <Field
        label="Médicaments actuels"
        value={joinList(value.medications)}
        onChangeText={(raw) => onChange({ medications: splitList(raw) })}
        helper="Séparés par des virgules. Léa s'en sert pour mieux prononcer les noms."
        autoCapitalize="sentences"
        returnKeyType="next"
      />
      <Field
        label="Nom de votre médecin traitant"
        value={value.gpName}
        onChangeText={(gpName) => onChange({ gpName })}
        autoCapitalize="words"
        returnKeyType="done"
      />
    </View>
  );
}

const styles = StyleSheet.create({
  stack: {
    gap: spacing.sm,
  },
  consentBlock: {
    gap: spacing.xs,
    paddingTop: spacing.xs,
  },
  consentHeading: {
    ...typography.label,
    color: colors.ink,
  },
  consentRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.sm,
    backgroundColor: colors.surface,
    borderRadius: radius.small,
    borderWidth: 1,
    borderColor: colors.border,
    padding: spacing.sm,
  },
  consentCopy: {
    flex: 1,
    gap: 2,
  },
  consentTitle: {
    fontSize: 15,
    fontWeight: '600',
    color: colors.ink,
  },
  consentMeta: {
    ...typography.meta,
    lineHeight: 17,
    color: colors.inkSecondary,
  },
});
