package fr.alan.patient.subsystem.privacy

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * Holds the Kotlin `Redactor` to the same fixture as `moshi-lite/lib/tests/parity.rs`.
 *
 * The port exists because the Rust crate cannot be loaded by the app (no cdylib, no JNI, no
 * NDK on the build host). A port that is only spot-checked drifts quietly, and here drifting
 * means an identifier leaving the device. So both implementations read one file and a
 * divergence fails whichever side is wrong.
 */
class RedactorParityTest {

    /** Locate the fixture from either the Gradle working dir or the module dir. */
    private fun fixtureFile(): File {
        val candidates = listOf(
            "../fixtures/redaction_cases.json",
            "../../fixtures/redaction_cases.json",
            "moshi-lite/fixtures/redaction_cases.json",
        )
        for (path in candidates) {
            val file = File(path)
            if (file.exists()) return file
        }
        // Fail loudly rather than skipping: a silently-skipped parity test is worse than none,
        // because it reads as coverage in the report.
        throw AssertionError(
            "redaction_cases.json not found. Tried: ${candidates.joinToString()}. " +
                "Run from moshi-lite/android so ../fixtures resolves."
        )
    }

    private fun fixture(): JSONObject = JSONObject(fixtureFile().readText(Charsets.UTF_8))

    private fun knownNames(doc: JSONObject): List<String> {
        val arr = doc.getJSONArray("known_names")
        return (0 until arr.length()).map { arr.getString(it) }
    }

    @Test
    fun everyFixtureCaseMatchesTheKotlinRedactor() {
        val doc = fixture()
        val redactor = Redactor(knownNames(doc))
        val cases = doc.getJSONArray("cases")
        assertTrue("fixture has no cases", cases.length() > 0)

        val failures = mutableListOf<String>()
        for (index in 0 until cases.length()) {
            val case = cases.getJSONObject(index)
            val id = case.optString("id", "<no id>")
            val input = case.getString("input")
            val expected = case.getString("expected")

            val result = redactor.scrub(input)
            if (result.text != expected) {
                failures += "$id:\n  input    \"$input\"\n  expected \"$expected\"\n  actual   \"${result.text}\""
                continue
            }

            val expectedKinds = case.getJSONArray("redactions").let { arr ->
                (0 until arr.length()).map { arr.getString(it) }.sorted().distinct()
            }
            val actualKinds = result.redactions.map { it.kind }.sorted().distinct()
            if (expectedKinds != actualKinds) {
                failures += "$id: kinds expected $expectedKinds, actual $actualKinds"
            }
        }

        assertTrue(
            "${failures.size} fixture case(s) diverged from the Kotlin redactor:\n\n" +
                failures.joinToString("\n\n"),
            failures.isEmpty(),
        )
    }

    @Test
    fun aReferenceIsNeverRedacted() {
        // The pseudonymity anchor. If this ever regresses, the cloud can no longer correlate
        // sessions and the product breaks in a way nobody would notice for weeks.
        val r = Redactor(listOf("Jeanne"))
        assertTrue(r.redact("mem_a3f2f1 dit bonjour").contains("mem_a3f2f1"))
    }

    @Test
    fun theFixtureCoversEveryRedactionKind() {
        val doc = fixture()
        val cases = doc.getJSONArray("cases")
        val seen = mutableSetOf<String>()
        for (index in 0 until cases.length()) {
            val arr = cases.getJSONObject(index).getJSONArray("redactions")
            for (k in 0 until arr.length()) seen += arr.getString(k)
        }
        for (required in listOf("phone", "email", "date", "postal", "name")) {
            assertTrue("fixture has no case for $required", seen.contains(required))
        }
    }

    @Test
    fun multipleOccurrencesAreCounted() {
        val r = Redactor()
        val result = r.scrub("06 10 67 87 58 puis 07 11 22 33 44")
        assertEquals(2, result.total)
        assertEquals(2, result.redactions.first { it.kind == "phone" }.count)
    }
}
