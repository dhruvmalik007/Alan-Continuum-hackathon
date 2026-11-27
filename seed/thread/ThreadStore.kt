package fr.alan.patient.subsystem.memory

import android.content.Context
import fr.alan.patient.data.ThreadStatus
import fr.alan.patient.data.ThreadView
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/**
 * Symptom threads: the open loops that must survive decay.
 *
 * Ported from `moshi-lite/lib/src/thread.rs`. The important property is the one the Rust
 * version calls out: a thread is **pinned by status, not ranked by similarity**. "Mal au genou"
 * from last Monday stays in context next Friday because it is still `OPEN`, not because a
 * cosine score happened to keep it above a threshold.
 *
 * This is also the correction to the previous Memory screen. That screen fetched buckets from
 * the server and drew embedding sparklines — the vectors were true but told a patient nothing.
 * A named complaint with a status and a start date is what a person can actually read.
 *
 * Storage is a single JSON file in app-private storage. The phone is the only place this ever
 * lives: no symptom text is uploaded. Only `mem_<hex>` due dates go to the server, for the
 * missed-check-in reconcile.
 */
class ThreadStore(private val store: File) {

    /** Convenience for the app: threads live in private app storage and nowhere else. */
    constructor(context: Context) : this(File(context.filesDir, "threads.json"))

    private val file: File get() = store

    private fun read(): MutableList<ThreadView> {
        if (!file.exists()) return mutableListOf()
        return runCatching {
            val arr = JSONArray(file.readText(Charsets.UTF_8))
            (0 until arr.length()).map { fromJson(arr.getJSONObject(it)) }.toMutableList()
        }.getOrElse { mutableListOf() }
    }

    private fun write(threads: List<ThreadView>) {
        val arr = JSONArray()
        threads.forEach { arr.put(toJson(it)) }
        file.writeText(arr.toString(), Charsets.UTF_8)
    }

    /** All threads, open first, then newest — the order the rail renders. */
    fun all(): List<ThreadView> =
        read().sortedWith(
            compareByDescending<ThreadView> { it.status.isPinned() }
                .thenByDescending { it.lastReportedAt ?: it.openedAt }
        )

    fun open(): List<ThreadView> = all().filter { it.status.isPinned() }

    fun byId(id: Long): ThreadView? = read().firstOrNull { it.id == id }

    /**
     * Record a symptom report, opening a thread or updating the one that already covers it.
     *
     * Matching is lexical on the symptom key, not on an embedding. A fuzzy match here would
     * merge "mal au genou" with "mal à la hanche" — different joints, different escalation — so
     * the rule is conservative: same key means same thread, otherwise a new one.
     */
    fun report(symptomKey: String, symptom: String, at: Long, evidenceTurnId: Long): ThreadView {
        val threads = read()
        val existing = threads.firstOrNull {
            it.symptomKey.equals(symptomKey, ignoreCase = true) && it.status.isPinned()
        }

        val updated = if (existing != null) {
            existing.copy(
                lastReportedAt = at,
                evidence = (existing.evidence + evidenceTurnId).distinct(),
                // A repeat moves an open thread into monitoring: it is not resolved, and it is
                // no longer a single episode.
                status = if (existing.status == ThreadStatus.OPEN) {
                    ThreadStatus.MONITORING
                } else {
                    existing.status
                },
                occurrence = "Récurrent",
            )
        } else {
            // Occurrence is Recurrent when a resolved thread with the same key exists: the
            // symptom came back, which is clinically different from a first episode.
            val recurrent = threads.any {
                it.symptomKey.equals(symptomKey, ignoreCase = true) && !it.status.isPinned()
            }
            ThreadView(
                id = (threads.maxOfOrNull { it.id } ?: 0L) + 1,
                symptomKey = symptomKey,
                symptom = symptom,
                status = ThreadStatus.OPEN,
                openedAt = at,
                lastReportedAt = at,
                severity = "à préciser",
                evidence = listOf(evidenceTurnId),
                occurrence = if (recurrent) "Récurrent" else "Ponctuel",
            )
        }

        val next = threads.filter { it.id != updated.id } + updated
        write(next)
        return updated
    }

    /**
     * Close a thread. Only ever from an explicit patient action.
     *
     * Never inferred from silence or from a "that feels better" — a thread closed by the system
     * would drop a real problem out of context while the patient still has it.
     */
    fun resolve(id: Long): ThreadView? {
        val threads = read()
        val index = threads.indexOfFirst { it.id == id }
        if (index < 0) return null
        val resolved = threads[index].copy(status = ThreadStatus.RESOLVED)
        threads[index] = resolved
        write(threads)
        return resolved
    }

    /** Mark as under watch without closing. Used when the agent escalates but nothing is answered. */
    fun monitor(id: Long): ThreadView? {
        val threads = read()
        val index = threads.indexOfFirst { it.id == id }
        if (index < 0) return null
        val monitored = threads[index].copy(status = ThreadStatus.MONITORING)
        threads[index] = monitored
        write(threads)
        return monitored
    }

    private fun toJson(t: ThreadView) = JSONObject().apply {
        put("id", t.id)
        put("symptom_key", t.symptomKey)
        put("symptom", t.symptom)
        put("status", t.status.name)
        put("opened_at", t.openedAt)
        t.lastReportedAt?.let { put("last_reported_at", it) }
        put("severity", t.severity)
        put("evidence", JSONArray(t.evidence))
        put("occurrence", t.occurrence)
    }

    private fun fromJson(o: JSONObject): ThreadView {
        val evidenceArr = o.optJSONArray("evidence") ?: JSONArray()
        return ThreadView(
            id = o.getLong("id"),
            symptomKey = o.optString("symptom_key", o.optString("symptom")),
            symptom = o.getString("symptom"),
            status = ThreadStatus.valueOf(o.optString("status", ThreadStatus.OPEN.name)),
            openedAt = o.getLong("opened_at"),
            lastReportedAt = if (o.has("last_reported_at")) o.getLong("last_reported_at") else null,
            severity = o.optString("severity", "à préciser"),
            evidence = (0 until evidenceArr.length()).map { evidenceArr.getLong(it) },
            occurrence = o.optString("occurrence", "Ponctuel"),
        )
    }

    companion object {
        /**
         * Symptom keys, derived lexically from the patient's words.
         *
         * Deliberately small and inspectable: these are the complaints a post-operative
         * 80-year-old actually reports, and a clinician can read the list and check it. An
         * embedding would generalise further and be impossible to audit.
         */
        private val KEYS = listOf(
            "genou" to "Douleur au genou",
            "hanche" to "Douleur à la hanche",
            "dos" to "Douleur au dos",
            "épaule" to "Douleur à l'épaule",
            "cheville" to "Cheville douloureuse",
            "jambe" to "Jambes lourdes",
            "chute" to "Chute",
            // "tombé" alone misses "tombée", "tombés", "tombées" — and the patients this is
            // built for are overwhelmingly women, so the masculine form alone would miss most
            // falls. Matching on the stem is the correct choice here, not a shortcut.
            "tomb" to "Chute",
            "essouffl" to "Essoufflement",
            "respir" to "Gêne respiratoire",
            "toux" to "Toux",
            "fièvre" to "Fièvre",
            "vertige" to "Vertiges",
            "fatigu" to "Fatigue",
            "appétit" to "Perte d'appétit",
            "dormir" to "Trouble du sommeil",
            "sommeil" to "Trouble du sommeil",
            // Stems, not inflected forms. "seul" and "fatigué" miss "seule", "seuls" and
            // "fatiguée", and the patients here are mostly women — matching the masculine
            // singular alone silently drops the common case.
            "seul" to "Isolement",
            "isol" to "Isolement",
            "moral" to "Moral",
            "médicament" to "Observance du traitement",
            "comprimé" to "Observance du traitement",
            "oubli" to "Oubli de traitement",
            "pansement" to "Plaie / pansement",
            "cicatrice" to "Cicatrice",
            "gonfl" to "Œdème",
            "poids" to "Poids",
        )

        /** `null` when nothing recognisable is said — no thread should be invented for small talk. */
        fun keyFor(text: String): Pair<String, String>? {
            val lower = text.lowercase()
            return KEYS.firstOrNull { lower.contains(it.first) }?.let { it.first to it.second }
        }
    }
}
