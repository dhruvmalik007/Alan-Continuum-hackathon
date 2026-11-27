package fr.alan.patient.subsystem.followup

import fr.alan.patient.data.SignalView
import org.json.JSONObject

/**
 * The four EPOF signals from the ALD / PRADO protocol, evaluated locally.
 *
 * E — Essoufflement, P — Prise de poids, O — Œdèmes, F — Fatigue / observance.
 *
 * Two rules shape this file:
 *
 *  1. **Every trigger names the sentence that caused it.** A signal the patient cannot inspect
 *     is a signal she cannot contest, and a false positive that wakes her daughter at 3 a.m.
 *     with no explanation erodes the channel for the one time it matters.
 *  2. **No score.** The protocol gives thresholds, not probabilities. "Gain ≥ 2 kg in 2–3 days"
 *     is a rule; turning it into 0.73 of a risk would invent precision the protocol does not
 *     have.
 *
 * The weight signal is structurally unavailable in this build: the wearable dataset has no
 * weight data type (Thryve ships steps, sleep, heart rate and VO2max). `SignalView.triggered`
 * stays false for P and the reason is reported rather than the rule being silently dropped.
 */
class Signals(protocol: JSONObject) {

    private data class Rule(
        val letter: String,
        val label: String,
        val cues: List<String>,
        val escalation: String,
    )

    private val rules: List<Rule> = protocol.getJSONObject("signals").let { signals ->
        signals.keys().asSequence().map { letter ->
            val entry = signals.getJSONObject(letter)
            val cues = entry.optJSONArray("cues")
            Rule(
                letter = letter,
                label = entry.optString("full_label", entry.optString("label", letter)),
                cues = if (cues == null) emptyList()
                else (0 until cues.length()).map { cues.getString(it).lowercase() },
                escalation = entry.optString("escalation", "reinforced"),
            )
        }.toList()
    }

    private val referenceWeightKg: Double =
        protocol.optJSONObject("reference_constants")?.optDouble("weight_kg", Double.NaN)
            ?: Double.NaN

    /**
     * Evaluate every rule over one utterance plus any recent weight readings.
     *
     * A triggered signal reports the matched cue, not the whole sentence: the cue is what the
     * rule fired on, and quoting more invites the reader to assume the rule understood more
     * than it did.
     */
    fun evaluate(utterance: String, recentWeightsKg: List<Double> = emptyList()): List<SignalView> {
        val lower = utterance.lowercase()
        return rules.map { rule ->
            if (rule.letter == "P") {
                weightSignal(recentWeightsKg)
            } else {
                val hit = rule.cues.firstOrNull { lower.contains(it) }
                SignalView(
                    letter = rule.letter,
                    label = rule.label,
                    triggered = hit != null,
                    evidence = when {
                        hit != null -> "« $hit »"
                        rule.cues.isEmpty() -> "aucun critère textuel"
                        else -> "aucun signe rapporté"
                    },
                    escalation = rule.escalation,
                )
            }
        }
    }

    /** Only fires when a reading is at least the protocol threshold above the discharge weight. */
    private fun weightSignal(readings: List<Double>): SignalView {
        val label = rules.firstOrNull { it.letter == "P" }?.label ?: "Prise de poids"
        if (readings.isEmpty() || referenceWeightKg.isNaN()) {
            return SignalView(
                letter = "P",
                label = label,
                triggered = false,
                // The honest gap: a rule that cannot be evaluated must say so, or a reader
                // assumes the patient gained no weight rather than that nothing was measured.
                evidence = "aucune mesure de poids disponible",
                escalation = "priority",
            )
        }
        // One reading is enough, because the protocol compares against the *discharge* weight:
        // "gain ≥ +2 kg par rapport au poids de sortie". Requiring two readings invented a
        // condition the protocol does not have, and quietly disabled the rule for anyone whose
        // first measurement was today.
        val gain = readings.max() - referenceWeightKg
        return SignalView(
            letter = "P",
            label = label,
            triggered = gain >= 2.0,
            evidence = "%+.1f kg par rapport au poids de sortie (%.1f kg)".format(gain, referenceWeightKg),
            escalation = "priority",
        )
    }

    /** Any priority signal must reach the relative regardless of their chosen frequency. */
    fun requiresImmediateEscalation(signals: List<SignalView>): Boolean =
        signals.any { it.triggered && it.escalation == "priority" }
}
