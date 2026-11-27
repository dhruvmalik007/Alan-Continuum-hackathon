package fr.alan.patient.subsystem.privacy

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The gate as the app actually calls it — `AgentRepository.turn()` for every utterance.
 *
 * The parity fixture proves the redactor matches Rust. This proves the *policy*: what one
 * destination is allowed to see versus another. The distinction is the whole reason the gate
 * has destinations at all, and getting it backwards is silent — the turn still works, the
 * patient notices nothing, and the data has left France.
 */
class EgressGateTest {

    private val patient = "Jeanne"

    private fun gate() = EgressGate(listOf(patient))

    @Test
    fun theAgentsOwnZoneGetsTheSymptomWithTheNameRemoved() {
        // The agent must hear what is wrong. It must not hear who.
        val decision = gate().review(
            "Jeanne est tombée cette nuit, elle a très mal à la hanche, rappelez le 06 10 67 87 58",
            EgressGate.Destination.OwnedZone,
        )
        assertTrue("the turn must be allowed to proceed", decision.allowed)
        assertTrue("the symptom must survive", decision.text.contains("hanche"))
        assertFalse("the name must not", decision.text.contains(patient))
        assertFalse("the phone must not", decision.text.contains("06 10 67 87 58"))
        assertTrue(decision.redactedCount >= 2)
    }

    @Test
    fun clinicalTextMayReachOurZone() {
        // Deliberate departure from the Rust crate, which refused all clinical text to compute.
        // That is right for Modal and wrong for our own GCP deployment: refusing every symptom
        // would leave the agent unable to hear what is wrong with the patient.
        val decision = gate().review("j'ai mal au genou", EgressGate.Destination.OwnedZone)
        assertTrue(decision.allowed)
        assertTrue(decision.text.contains("genou"))
    }

    @Test
    fun aThirdPartyComputeHostGetsNothingClinical() {
        val decision = gate().review("j'ai mal au genou", EgressGate.Destination.Compute)
        assertFalse(decision.allowed)
        assertTrue(decision.reason.contains("certified zone"))
    }

    @Test
    fun aThirdPartyComputeHostGetsNothingIdentifying() {
        val decision = gate().review("appelez Jeanne au 0610678758", EgressGate.Destination.Compute)
        assertFalse(decision.allowed)
    }

    @Test
    fun redactionDoesNotLaunderAPayloadIntoAPermittedClass() {
        // The bug this pins: the gate classified the SCRUBBED text, so removing identifiers
        // turned an Identified payload into Synthetic and let it through to a third-party host.
        // Classifying the original is the fix; the redactor's own findings are the backstop.
        val decision = gate().review("appelez Jeanne au 0610678758", EgressGate.Destination.Compute)
        assertFalse("scrubbing must not downgrade the class", decision.allowed)
    }

    @Test
    fun aNameTheClassifierCannotSeeStillBlocks() {
        // "Jeanne" is not structurally identifiable — classify() cannot see a name. So the
        // payload classifies as Synthetic and only the redactor's finding stops it. That is the
        // second line of defence, and it is the one that must hold.
        val decision = gate().review("Jeanne est passée hier", EgressGate.Destination.Compute)
        assertFalse(
            "a known name must block even when classification misses it",
            decision.allowed,
        )
    }

    @Test
    fun harmlesslySyntheticTextStillPassesToCompute() {
        val decision = gate().review("bonjour, comment allez-vous ?", EgressGate.Destination.Compute)
        assertTrue(decision.allowed)
    }

    @Test
    fun aRelativeGetsAPointerNeverContent() {
        // A relative is a third party on a non-certified processor. They are told something
        // needs attention, in the app — not in a message thread.
        val decision = gate().review(
            "je suis tombée, j'ai mal à la hanche",
            EgressGate.Destination.Relative,
        )
        assertTrue(decision.allowed)
        assertEquals(EgressGate.POINTER, decision.text)
        assertFalse(decision.text.contains("hanche"))
        assertFalse(decision.text.contains("tomb"))
    }

    @Test
    fun theReferenceSurvivesEveryDestination() {
        // `mem_` is the pseudonymity anchor: the cloud can correlate sessions without knowing
        // who the person is. Redacting it would break the product and buy nothing.
        for (destination in EgressGate.Destination.entries) {
            val decision = gate().review("mem_7e039584 suivi", destination)
            if (destination == EgressGate.Destination.Relative) continue // pointer replaces all
            assertTrue(
                "reference must survive $destination",
                decision.text.contains("mem_7e039584"),
            )
        }
    }

    @Test
    fun aStateCardFullOfHistoryIsRedactedTheSameWay() {
        // `/turn` posts the discharge summary in `state_card`. Before this wiring, up to 1,800
        // characters of it went out untouched.
        val card = "Dossier: Jeanne, née le 12/03/1941, prothèse totale de genou. " +
            "Sortie le 26/11/2026. Contact fille: 06 10 67 87 58."
        val decision = gate().review(card, EgressGate.Destination.OwnedZone)
        assertFalse(decision.text.contains(patient))
        assertFalse(decision.text.contains("12/03/1941"))
        assertFalse(decision.text.contains("06 10 67 87 58"))
        assertTrue("the clinical content stays", decision.text.contains("genou"))
    }

    @Test
    fun classificationOfTheCommonCases() {
        val g = gate()
        assertEquals(EgressGate.DataClass.Synthetic, g.classify("bonjour"))
        assertEquals(EgressGate.DataClass.Clinical, g.classify("j'ai mal au genou"))
        assertEquals(EgressGate.DataClass.Identified, g.classify("appelez le 06 10 67 87 58"))
        assertEquals(
            EgressGate.DataClass.IdentifiedClinical,
            g.classify("Jeanne a mal au genou, 12/03/1941"),
        )
    }

    @Test
    fun anEmptyTurnIsHarmless() {
        val decision = gate().review("", EgressGate.Destination.OwnedZone)
        assertTrue(decision.allowed)
        assertEquals("", decision.text)
        assertEquals(0, decision.redactedCount)
    }
}
