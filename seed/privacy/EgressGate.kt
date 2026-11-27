package fr.alan.patient.subsystem.privacy

/**
 * The egress gate: one choke point deciding what may leave the phone, and in what form.
 *
 * Ported from `moshi-lite/lib/src/egress.rs`, with one deliberate change. The Rust version
 * refused *all* clinical text destined for compute, which is correct for Modal (not
 * HDS-certified, routes through Virginia) but wrong for our own zone: the agent runs on
 * Qovery / GCP in France, and refusing every symptom would mean the agent never hears what is
 * wrong with the patient. So the destination carries the trust level:
 *
 *  - [Destination.OwnedZone] — our own Qovery/GCP France deployment. Identifiers are removed,
 *    clinical wording is allowed. The gate needs « j'ai mal à la hanche » to work.
 *  - [Destination.Compute] — a third-party processor (Modal). Nothing clinical, nothing
 *    identifying.
 *  - [Destination.Relative] — Telegram. A pointer only, never content.
 *
 * The invariant that survives every destination: **a name, phone, email, date or postal code
 * never leaves this class**. That is what the redactor enforces, and what the parity fixture
 * measures.
 */
class EgressGate(
    knownNames: List<String> = emptyList(),
    private val redactor: Redactor = Redactor(knownNames),
) {

    enum class Destination {
        /** Our own Qovery / GCP deployment in France. */
        OwnedZone,

        /** A third-party inference host. No clinical content, no identifiers. */
        Compute,

        /** A relative over Telegram. A pointer, never content. */
        Relative,
    }

    enum class DataClass {
        /** No identifier and no clinical term. */
        Synthetic,
        /** Carries an identifier. */
        Identified,
        /** Carries a clinical term (symptom, medication, diagnosis). */
        Clinical,
        /** Both. */
        IdentifiedClinical,
    }

    data class Decision(
        val allowed: Boolean,
        val text: String,
        val redactions: List<Redactor.Redaction>,
        val reason: String = "",
    ) {
        val redactedCount: Int get() = redactions.sumOf { it.count }
    }

    /** Run the redactor and report what it removed. Used for every outbound turn. */
    fun review(text: String, destination: Destination): Decision {
        // Classify the ORIGINAL text, not the scrubbed one.
        //
        // The first version classified the redacted string, which meant redaction laundered the
        // payload into a permitted class: "appelez Jeanne au 0610678758" became
        // "appelez [nom] au [téléphone]", which contains no identifier and no clinical term, so
        // it classified as Synthetic and was allowed to a third-party host. The identifiers were
        // gone, but a heuristic that needed correcting is not a heuristic to trust with the next
        // sentence.
        val dataClass = classify(text)
        val scrubbed = redactor.scrub(text)

        return when (destination) {
            // Identifiers already gone; clinical wording is what the agent is for.
            Destination.OwnedZone ->
                Decision(true, scrubbed.text, scrubbed.redactions)

            Destination.Compute -> when {
                dataClass == DataClass.Identified || dataClass == DataClass.IdentifiedClinical ->
                    Decision(
                        allowed = false,
                        text = scrubbed.text,
                        redactions = scrubbed.redactions,
                        reason = "identifying content stays on the device",
                    )
                dataClass == DataClass.Clinical ->
                    Decision(
                        allowed = false,
                        text = scrubbed.text,
                        redactions = scrubbed.redactions,
                        reason = "clinical content stays in the certified zone",
                    )
                // Second line of defence, and the reason this is an `else if` rather than a
                // fall-through: the redactor finding something the classifier missed is
                // evidence the classifier is unreliable for this payload. Returning the
                // scrubbed text would reward that miss with a transfer.
                scrubbed.redactions.isNotEmpty() ->
                    Decision(
                        allowed = false,
                        text = scrubbed.text,
                        redactions = scrubbed.redactions,
                        reason = "redaction found content the classifier missed",
                    )
                else ->
                    Decision(true, scrubbed.text, scrubbed.redactions)
            }

            // A relative is a third party on a non-certified processor. They are told that
            // something needs attention, in the app, not in a message thread.
            Destination.Relative ->
                Decision(
                    allowed = true,
                    text = POINTER,
                    redactions = scrubbed.redactions + Redactor.Redaction("contenu", POINTER),
                    reason = "pointer only, never content",
                )
        }
    }

    /** Classify by inspection. Conservative on purpose: a false positive costs a refusal. */
    fun classify(text: String): DataClass {
        val lower = text.lowercase()
        val clinical = CLINICAL_TERMS.any { lower.contains(it) }
        val identified = looksIdentifying(lower)
        return when {
            identified && clinical -> DataClass.IdentifiedClinical
            identified -> DataClass.Identified
            clinical -> DataClass.Clinical
            else -> DataClass.Synthetic
        }
    }

    /**
     * Structural checks for the identifier shapes that matter in French text.
     *
     * Names are not guessed here — that is the redactor's job, using the names the profile
     * already holds. This looks only for shapes a scanner can find.
     */
    private fun looksIdentifying(lower: String): Boolean {
        if (lower.count { it.isDigit() } >= 10) return true
        if (lower.contains('@') && lower.contains('.')) return true
        // dd/mm/yyyy, dd.mm.yyyy, dd-mm-yyyy
        val pattern = Regex("""\d{2}[/.\-]\d{2}[/.\-]\d{4}""")
        return pattern.containsMatchIn(lower)
    }

    companion object {
        /** The only thing a relative ever receives from the gate. */
        const val POINTER =
            "Léa vous a laissé un message. Ouvrez l'application Alan Continuum pour l'écouter."

        /**
         * Clinical vocabulary. Deliberately broad: these are the words that make a sentence
         * health data rather than small talk.
         */
        val CLINICAL_TERMS = listOf(
            "douleur", "mal", "fièvre", "fievre", "saigne", "saignement", "toux", "vomi",
            "nausée", "nausee", "vertige", "gonflé", "gonfle", "comprimé", "comprime",
            "doliprane", "médicament", "medicament", "ordonnance", "dose", "mg", "traitement",
            "pansement", "cicatrice", "infection", "essouffl", "respir", "opér", "oper",
            "chute", "tombé", "tombee", "tombe", "hanche", "genou", "cheville", "mollet",
            "diabète", "diabete", "cardio", "tension", "insuffisance", "ald", "gir",
        )
    }
}
