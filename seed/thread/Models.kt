package fr.alan.patient.data

/**
 * The three types the seed modules depend on.
 *
 * Extracted verbatim from the working build so `seed/thread` and `seed/privacy` compile
 * without dragging in the rest of the app. Copy this file alongside them and the seed
 * directory is self-contained apart from Android itself.
 */

/**
 * Lifecycle of a symptom thread. Mirrors `ThreadStatus` in `thread.rs`.
 *
 * `REFERRED` is terminal for the agent: once a clinician owns a problem, automation must not
 * move it. That is a safety property, not a UI state.
 */
enum class ThreadStatus {
    OPEN,
    MONITORING,
    RESOLVED,
    REFERRED;

    /** Pinned statuses survive decay and are always shown. */
    fun isPinned(): Boolean = this == OPEN || this == MONITORING || this == REFERRED

    val label: String
        get() = when (this) {
            OPEN -> "En cours"
            MONITORING -> "Surveillance"
            RESOLVED -> "Terminé"
            REFERRED -> "Adressé"
        }
}

/**
 * One symptom the patient reported, across one or more conversations.
 *
 * This replaces the vector as the unit the Memory screen shows. The vector was honest — it is
 * what the store really holds — but a patient cannot read 64 int8 components and learn anything
 * about her own health. A named complaint with a status and a date is knowledge; the vector is
 * an implementation detail.
 */
data class ThreadView(
    val id: Long,
    /** Stable key used to decide whether a new report belongs to this thread. */
    val symptomKey: String,
    /** The patient's words, as a readable label. */
    val symptom: String,
    val status: ThreadStatus,
    val openedAt: Long,
    val lastReportedAt: Long?,
    val severity: String,
    /** Ids of the turns that reported it, so the detail screen can link back. */
    val evidence: List<Long>,
    /** "Ponctuel" or "Récurrent" — recurrence changes how the agent should ask. */
    val occurrence: String,
)

/**
 * One EPOF signal evaluation from the ALD / PRADO protocol.
 *
 * `triggered` is only ever set by a rule that can be pointed at the sentence that caused it.
 * There is no score here — the protocol's thresholds are what they are.
 */
data class SignalView(
    val letter: String,
    val label: String,
    val triggered: Boolean,
    val evidence: String,
    val escalation: String,
)

/**
 * Follow-up state for the current check-in window.
 *
 * Both sides report here: the phone knows the schedule (it fires the call), and the server
 * knows whether a check-in actually happened (so it can escalate a missed one).
 */
data class FollowUpState(
    val dayIndex: Int,
    val totalDays: Int,
    val phaseLabel: String,
    val nextDueAt: Long?,
    val lastCheckInAt: Long?,
    val missedCount: Int,
    val activeSignals: List<SignalView>,
)
