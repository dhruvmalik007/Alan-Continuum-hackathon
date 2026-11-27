package fr.alan.patient.subsystem.privacy

/**
 * French identifier redaction, ported from `moshi-lite/lib/src/redact.rs`.
 *
 * Why a port rather than a binding: the crate is an `rlib` with no JNI or uniffi seam, and the
 * host has no Android NDK, so the Rust implementation cannot be loaded by the app at all. The
 * app has been sending raw transcripts to the agent this whole time. A faithful port that
 * actually runs beats a perfect implementation that never does.
 *
 * Faithfulness is not a claim, it is a test: `fixtures/redaction_cases.json` is read by both
 * `lib/tests/parity.rs` and `RedactorParityTest`, and a divergence fails whichever side is
 * wrong.
 *
 * Rules, unchanged from the Rust:
 *  - phones (10+ digits, separators allowed, a leading `+` is part of the number)
 *  - emails
 *  - dates `dd/mm/yyyy`, `dd.mm.yyyy`, `dd-mm-yyyy`
 *  - bare 5-digit postal codes
 *  - known names, longest first, whole-word, case-insensitive
 *
 * `mem_<hex>` is deliberately **preserved**. It is the pseudonymity anchor: the reference is
 * what lets the cloud correlate sessions without knowing who the person is.
 */
class Redactor(knownNames: List<String> = emptyList()) {

    /** One replacement, for the audit record. Never the removed text. */
    data class Redaction(val kind: String, val placeholder: String, var count: Int = 1)

    data class Result(val text: String, val redactions: List<Redaction>) {
        val total: Int get() = redactions.sumOf { it.count }
        val isClean: Boolean get() = redactions.isEmpty()
    }

    // Longest first, so "Jeanne-Marie" is replaced before "Jeanne".
    private val names: List<String> =
        knownNames.filter { it.length > 1 }.sortedByDescending { it.length }

    fun scrub(text: String): Result {
        if (text.isEmpty()) return Result("", emptyList())

        val out = StringBuilder(text.length)
        val counts = LinkedHashMap<String, Redaction>()
        var i = 0

        fun bump(kind: String, placeholder: String) {
            val existing = counts[kind]
            if (existing == null) {
                counts[kind] = Redaction(kind, placeholder)
            } else {
                existing.count += 1
            }
        }

        while (i < text.length) {
            // A reference is preserved verbatim: mem_ followed by hex or underscore.
            if (text.startsWith("mem_", i)) {
                var j = i + 4
                while (j < text.length && (text[j].isHexDigit() || text[j] == '_')) j++
                if (j > i + 4) {
                    out.append(text, i, j)
                    i = j
                    continue
                }
            }

            // Email: scan back and forward from an '@'.
            if (text[i] == '@') {
                var left = i
                while (left > 0 && isEmailChar(text[left - 1])) left--
                var right = i + 1
                while (right < text.length && (isEmailChar(text[right]) || text[right] == '.')) right++
                if (left < i && right > i + 1) {
                    // Drop the already-emitted local part.
                    out.setLength(out.length - (i - left))
                    out.append(EMAIL)
                    bump("email", EMAIL)
                    i = right
                    continue
                }
            }

            // Digit runs: phones, dates, postal codes.
            if (text[i].isDigit()) {
                val start = i
                var j = i
                while (j < text.length && (text[j].isDigit() || isDateSeparator(text, j))) j++
                val run = text.substring(start, j)
                val digits = run.count { it.isDigit() }
                val classified = classifyRun(run, digits)
                if (classified != null) {
                    val (kind, placeholder) = classified
                    // A '+' immediately before a phone run is part of the number. Leaving it
                    // behind yields "+[téléphone]": a partial identifier surviving redaction.
                    if (kind == "phone" && out.isNotEmpty() && out.last() == '+') {
                        out.setLength(out.length - 1)
                    }
                    out.append(placeholder)
                    bump(kind, placeholder)
                    i = j
                    continue
                }
                out.append(text, start, j)
                i = j
                continue
            }

            out.append(text[i])
            i++
        }

        // Names last, over the already-scrubbed text, whole-word and case-insensitive.
        var scrubbed = out.toString()
        for (name in names) {
            val (next, hits) = replaceWholeWordIgnoreCase(scrubbed, name, NAME)
            scrubbed = next
            if (hits > 0) bump("name", NAME)
        }

        return Result(scrubbed, counts.values.toList())
    }

    /** The text with identifiers removed. The common case. */
    fun redact(text: String): String = scrub(text).text

    private fun Char.isHexDigit(): Boolean =
        this in '0'..'9' || this in 'a'..'f' || this in 'A'..'F'

    private fun isEmailChar(c: Char): Boolean =
        c.isLetterOrDigit() || c in "._%+-"

    /**
     * A separator only counts if a digit follows it.
     *
     * That single condition is what lets "06 10 67 87 58" read as one run while "12 mars"
     * and "en 2026 nous" do not.
     */
    private fun isDateSeparator(text: String, j: Int): Boolean {
        val sep = text[j] in "/.- " || text[j] == '\u00a0'
        return sep && j + 1 < text.length && text[j + 1].isDigit()
    }

    private fun classifyRun(run: String, digits: Int): Pair<String, String>? {
        val separators = run.count { it == '/' || it == '.' || it == '-' }
        // dd/mm/yyyy: 8 digits, 2 separators.
        if (digits == 8 && separators == 2) return "date" to DATE
        // A French phone carries 10 digits, with or without separators.
        if (digits >= 10) return "phone" to PHONE
        // A bare five-digit code is a postal code.
        if (digits == 5 && separators == 0) return "postal" to POSTAL
        return null
    }

    companion object {
        const val PHONE = "[téléphone]"
        const val EMAIL = "[courriel]"
        const val DATE = "[date]"
        const val POSTAL = "[code postal]"
        const val NAME = "[nom]"

        /**
         * Whole-word, case-insensitive replacement.
         *
         * Word boundaries matter: "Jeanne" must not match inside "Jeannette", or the app
         * redacts a stranger's name and still leaks the patient's.
         */
        internal fun replaceWholeWordIgnoreCase(
            haystack: String,
            needle: String,
            replacement: String,
        ): Pair<String, Int> {
            if (needle.isEmpty() || haystack.length < needle.length) return haystack to 0
            val lowerNeedle = needle.lowercase()
            val out = StringBuilder(haystack.length)
            var i = 0
            var hits = 0
            while (i < haystack.length) {
                if (i + needle.length <= haystack.length) {
                    val window = haystack.substring(i, i + needle.length)
                    val beforeOk = i == 0 || !haystack[i - 1].isLetterOrDigit()
                    val after = i + needle.length
                    val afterOk = after >= haystack.length || !haystack[after].isLetterOrDigit()
                    if (beforeOk && afterOk && window.lowercase() == lowerNeedle) {
                        out.append(replacement)
                        i = after
                        hits++
                        continue
                    }
                }
                out.append(haystack[i])
                i++
            }
            return out.toString() to hits
        }
    }
}
