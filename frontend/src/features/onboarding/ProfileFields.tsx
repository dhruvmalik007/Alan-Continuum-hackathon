import { StyleSheet, View } from 'react-native';

import { ChoiceRow, type Choice } from '@/components/ui/ChoiceRow';
import { Field } from '@/components/ui/Field';
import { joinList, splitList } from '@/features/onboarding/validation';
import { spacing } from '@/theme/tokens';
import type { LivesWith, Mobility, PatientProfile } from '@/types';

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
});
