package fr.alan.patient.subsystem.followup

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * EPOF signal evaluation against the protocol's own thresholds.
 *
 * The point of these tests is the *honesty* of a negative result. A rule that cannot be
 * evaluated (no weight readings) must say "nothing was measured", not report the patient as
 * fine — those are different statements and only one of them is true.
 */
class SignalsTest {

    private fun protocol(): JSONObject {
        val candidates = listOf(
            "../protocols/ald_prado.v1.json",
            "../../protocols/ald_prado.v1.json",
            "../assets/ald_prado.v1.json",
        )
        for (path in candidates) {
            val file = File(path)
            if (file.exists()) return JSONObject(file.readText(Charsets.UTF_8))
        }
        throw AssertionError("ald_prado.v1.json not found")
    }

    private fun signals() = Signals(protocol())

    @Test
    fun breathlessnessIsRecognisedFromThePatientsWording() {
        val result = signals().evaluate("je suis essoufflée quand je monte les escaliers")
        val e = result.first { it.letter == "E" }
        assertTrue("should trigger on 'essouffl'", e.triggered)
        assertTrue("must quote the cue it fired on", e.evidence.contains("essouffl"))
    }

    @Test
    fun orthopnoeaCountsAsBreathlessness() {
        val result = signals().evaluate("je dois dormir avec deux oreillers maintenant")
        assertTrue(result.first { it.letter == "E" }.triggered)
    }

    @Test
    fun oedemaIsRecognised() {
        val result = signals().evaluate("mes chevilles sont gonflées le soir")
        assertTrue(result.first { it.letter == "O" }.triggered)
    }

    @Test
    fun fatigueIsRecognised() {
        val result = signals().evaluate("je suis fatiguée depuis deux jours")
        assertTrue(result.first { it.letter == "F" }.triggered)
    }

    @Test
    fun aMissedDoseCountsAsAnAdherenceSignal() {
        val result = signals().evaluate("j'ai oublié de prendre mon comprimé ce matin")
        val f = result.first { it.letter == "F" }
        assertTrue(f.triggered)
        assertEquals("reinforced", f.escalation)
    }

    @Test
    fun ordinarySpeechTriggersNothing() {
        val result = signals().evaluate("bonjour, comment allez-vous aujourd'hui ?")
        assertTrue(result.none { it.triggered })
    }

    @Test
    fun weightCannotBeEvaluatedWithoutReadings() {
        // The honest gap. The wearable dataset has no weight type, so this rule is inactive —
        // and it says so instead of reporting the patient as stable.
        val p = signals().evaluate("je me sens bien", recentWeightsKg = emptyList())
            .first { it.letter == "P" }
        assertFalse(p.triggered)
        assertTrue(
            "must state that nothing was measured",
            p.evidence.contains("aucune mesure"),
        )
    }

    @Test
    fun aTwoKiloGainOverTheReferenceWeightTriggers() {
        val p = signals().evaluate("je me sens bien", recentWeightsKg = listOf(70.5))
            .first { it.letter == "P" }
        assertTrue("70.5 vs 68.0 is +2.5 kg", p.triggered)
        assertTrue(p.evidence.contains("2.5"))
    }

    @Test
    fun aSmallGainDoesNotTrigger() {
        val p = signals().evaluate("je me sens bien", recentWeightsKg = listOf(68.8))
            .first { it.letter == "P" }
        assertFalse(p.triggered)
    }

    @Test
    fun prioritySignalsRequireImmediateEscalation() {
        // E and O are 'priority' in the protocol: they bypass the relative's chosen frequency.
        val result = signals().evaluate("je suis essoufflée et mes jambes sont gonflées")
        assertTrue(signals().requiresImmediateEscalation(result))
    }

    @Test
    fun aReinforcedOnlySignalDoesNotBypassFrequency() {
        // F is 'reinforced', not 'priority'. Notifying a daughter at 3am for a missed pill
        // would train her to ignore the channel.
        val result = signals().evaluate("j'ai oublié mon comprimé")
        assertFalse(
            "F must not be treated as an emergency",
            signals().requiresImmediateEscalation(result),
        )
    }

    @Test
    fun everySignalCarriesAnEscalationLevel() {
        val result = signals().evaluate("rien à signaler")
        assertEquals(4, result.size)
        assertTrue(result.all { it.escalation.isNotBlank() })
    }
}
