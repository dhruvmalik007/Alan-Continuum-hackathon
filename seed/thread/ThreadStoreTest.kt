package fr.alan.patient.subsystem.memory

import fr.alan.patient.data.ThreadStatus
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.File
import java.nio.file.Files

/**
 * The symptom-thread lifecycle.
 *
 * These rules matter clinically, not cosmetically. A thread that closes itself drops a real
 * problem out of the agent's context while the patient still has it; a thread that never opens
 * means the agent asks generic questions instead of "and the knee?". So the assertions are
 * about transitions, not about storage.
 */
class ThreadStoreTest {

    private lateinit var file: File
    private lateinit var store: ThreadStore

    @Before
    fun setUp() {
        file = Files.createTempDirectory("threads").resolve("threads.json").toFile()
        store = ThreadStore(file)
    }

    private fun report(symptomKey: String, symptom: String, at: Long, turn: Long = at) =
        store.report(symptomKey, symptom, at, turn)

    @Test
    fun aFirstReportOpensAThread() {
        val thread = report("genou", "Douleur au genou", 1_000)
        assertEquals(ThreadStatus.OPEN, thread.status)
        assertEquals("Ponctuel", thread.occurrence)
        assertEquals(listOf(1_000L), thread.evidence)
    }

    @Test
    fun aRepeatMovesAnOpenThreadToMonitoring() {
        // Twice is no longer a single episode. Still not resolved.
        report("genou", "Douleur au genou", 1_000)
        val second = report("genou", "Douleur au genou", 2_000)
        assertEquals(ThreadStatus.MONITORING, second.status)
        assertEquals(2, second.evidence.size.toInt())
        assertEquals(1, store.all().size.toInt())
    }

    @Test
    fun theKeyIsCaseInsensitive() {
        report("genou", "Douleur au genou", 1_000)
        val second = report("GENOU", "Douleur au genou", 2_000)
        assertEquals(1, store.all().size)
        assertEquals(2, second.evidence.size.toInt())
    }

    @Test
    fun aDifferentSymptomOpensASecondThread() {
        report("genou", "Douleur au genou", 1_000)
        report("hanche", "Douleur à la hanche", 2_000)
        assertEquals(2, store.all().size)
    }

    @Test
    fun aRecurrenceOfAResolvedThreadIsMarkedRecurrent() {
        // Clinically different from a first episode: the symptom came back.
        val first = report("genou", "Douleur au genou", 1_000)
        store.resolve(first.id)
        val second = report("genou", "Douleur au genou", 5_000)
        assertEquals("Récurrent", second.occurrence)
        assertEquals(ThreadStatus.OPEN, second.status)
        assertTrue("a new thread id", second.id != first.id)
    }

    @Test
    fun resolvingClosesTheThreadButKeepsIt() {
        val thread = report("genou", "Douleur au genou", 1_000)
        val resolved = store.resolve(thread.id)
        assertEquals(ThreadStatus.RESOLVED, resolved?.status)
        // Kept, not deleted: the history is the patient's record.
        assertEquals(1, store.all().size)
        assertFalse(store.open().any { it.id == thread.id })
    }

    @Test
    fun aReportAfterResolvingOpensANewThreadRatherThanReopening() {
        val first = report("genou", "Douleur au genou", 1_000)
        store.resolve(first.id)
        report("genou", "Douleur au genou", 2_000)
        val all = store.all()
        assertEquals(2, all.size)
        assertTrue(all.any { it.status == ThreadStatus.RESOLVED })
        assertTrue(all.any { it.status == ThreadStatus.OPEN })
    }

    @Test
    fun aResolvedThreadIsStillMatchedForRecurrence() {
        // `report` must look at resolved threads too, or every recurrence looks like a first
        // episode and the agent never learns the pattern repeats.
        val first = report("chute", "Chute", 1_000)
        store.resolve(first.id)
        val second = report("chute", "Chute", 9_000)
        assertEquals("Récurrent", second.occurrence)
    }

    @Test
    fun threadsPersistAcrossInstances() {
        report("genou", "Douleur au genou", 1_000)
        val reopened = ThreadStore(file)
        assertEquals(1, reopened.all().size)
        assertEquals("Douleur au genou", reopened.all().first().symptom)
    }

    @Test
    fun openThreadsComeFirstThenNewest() {
        report("genou", "Douleur au genou", 1_000)
        val old = report("dos", "Douleur au dos", 500)
        store.resolve(old.id)
        val ordered = store.all()
        assertEquals(ThreadStatus.OPEN, ordered.first().status)
        assertEquals(ThreadStatus.RESOLVED, ordered.last().status)
    }

    @Test
    fun resolvingAnUnknownIdReturnsNull() {
        assertNull(store.resolve(999))
    }

    @Test
    fun monitorMarksWithoutClosing() {
        val thread = report("essouffl", "Essoufflement", 1_000)
        val monitored = store.monitor(thread.id)
        assertEquals(ThreadStatus.MONITORING, monitored?.status)
        assertTrue("monitoring is still pinned", monitored!!.status.isPinned())
    }

    @Test
    fun anEmptyStoreReturnsNothingRatherThanThrowing() {
        assertTrue(ThreadStore(file).all().isEmpty())
    }

    @Test
    fun aCorruptFileDoesNotCrashTheScreen() {
        file.parentFile?.mkdirs()
        file.writeText("not json at all {{{")
        // The rail must render empty instead of taking the app down. Losing the store is bad;
        // a crash loop on launch is worse, because the patient then cannot reach the call
        // button at all.
        assertTrue(ThreadStore(file).all().isEmpty())
    }
}

/**
 * Symptom-key derivation. Lexical and inspectable on purpose: a clinician can read the table
 * and disagree with it, which is not true of an embedding.
 */
class SymptomKeyTest {

    @Test
    fun aKneeComplaintMapsToTheKnee() {
        val key = ThreadStore.keyFor("j'ai très mal au genou depuis hier")
        assertEquals("genou", key?.first)
        assertEquals("Douleur au genou", key?.second)
    }

    @Test
    fun aFallIsRecognised() {
        // Assert the label, not which stem matched: "chute" and "tomb" are both fall keys and
        // picking one over the other is an implementation detail.
        for (text in listOf("je suis tombée cette nuit", "je suis tombé", "elle est tombée")) {
            assertEquals("failed for: $text", "Chute", ThreadStore.keyFor(text)?.second)
        }
    }

    @Test
    fun feminineAndPluralFormsAreAllRecognised() {
        // The bug this prevents: matching only the masculine singular. "tombe" does not match
        // "tombee", "seul" does not match "seule", "fatigue" does not match "fatiguee" -- and
        // the patients this is built for are mostly women. A key list of inflected forms
        // silently drops the common case, which is the one that must work.
        val cases = listOf(
            "je suis fatiguée" to "fatigu",
            "je me sens seule" to "seul",
            "j'ai oublié de prendre mon traitement" to "oubli",
            "j'ai les chevilles gonflées" to "cheville",
            "je suis tombée" to "tomb",
            "ils sont tombés" to "tomb",
        )
        for ((text, expected) in cases) {
            assertEquals("failed for: $text", expected, ThreadStore.keyFor(text)?.first)
        }
    }

    @Test
    fun breathlessnessIsRecognised() {
        assertEquals("essouffl", ThreadStore.keyFor("je suis essoufflée")?.first)
    }

    @Test
    fun lonelinessMapsToIsolation() {
        assertEquals("seul", ThreadStore.keyFor("je me sens seule")?.first)
    }

    @Test
    fun smallTalkCreatesNothing() {
        // Inventing a thread from "bonjour" would fill the rail with noise and teach the
        // patient to ignore it.
        assertNull(ThreadStore.keyFor("bonjour, comment allez-vous ?"))
        assertNull(ThreadStore.keyFor("il fait beau aujourd'hui"))
    }

    @Test
    fun matchingIsCaseInsensitive() {
        assertEquals("genou", ThreadStore.keyFor("J'AI MAL AU GENOU")?.first)
    }
}
