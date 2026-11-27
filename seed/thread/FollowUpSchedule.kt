package fr.alan.patient.subsystem.followup

import org.json.JSONObject
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.ZoneId
import java.time.temporal.ChronoUnit

/**
 * The ALD / PRADO follow-up schedule, as arithmetic.
 *
 * Pure functions over a protocol description, so the calendar logic is testable on the JVM
 * without WorkManager, a device, or a clock. The protocol itself is `assets/ald_prado.v1.json`
 * — distilled from the Assurance Maladie specimen — and is the only place a slot time appears.
 *
 * The schedule is J+1 to J+30 from discharge, with two check-ins a day at 09:30 and 18:30, a
 * GP review on J+7 and a weekly nurse visit from J+7. Day 0 is the discharge day, so a patient
 * discharged on Monday gets her first call Tuesday morning, not Monday afternoon.
 */
class FollowUpSchedule(protocol: JSONObject) {

    private val totalDays: Int = protocol.getJSONObject("enrolment").getInt("total_days")

    data class Phase(
        val fromDay: Int,
        val toDay: Int,
        val label: String,
        val slots: List<LocalTime>,
    )

    private val phases: List<Phase> = protocol.getJSONArray("phases").let { arr ->
        (0 until arr.length()).map { index ->
            val phase = arr.getJSONObject(index)
            val slots = phase.getJSONArray("slots")
            Phase(
                fromDay = phase.getInt("from_day"),
                toDay = phase.getInt("to_day"),
                label = phase.optString("label", ""),
                slots = (0 until slots.length()).map { LocalTime.parse(slots.getString(it)) },
            )
        }
    }

    data class Slot(
        val at: Instant,
        val dayIndex: Int,
        val phaseLabel: String,
        val totalDays: Int,
    ) {
        val isLast: Boolean get() = dayIndex >= totalDays
    }

    /** Which protocol day `now` falls on, or `null` once the 30-day programme has finished. */
    fun dayIndex(enrolledAt: Instant, now: Instant, zone: ZoneId): Int? {
        val start = LocalDate.ofInstant(enrolledAt, zone)
        val today = LocalDate.ofInstant(now, zone)
        val day = ChronoUnit.DAYS.between(start, today).toInt()
        return if (day in 1..totalDays) day else null
    }

    /** The phase covering a day, or `null` for day 0 and after the programme. */
    fun phaseFor(day: Int): Phase? = phases.firstOrNull { day in it.fromDay..it.toDay }

    /**
     * The next check-in after `after`, or `null` when the programme is over.
     *
     * Scans forward rather than assuming today: a phone that was off for three days must
     * schedule the next real slot, not a slot in the past that fires immediately and then
     * again on the next boot.
     */
    fun nextDue(enrolledAt: Instant, after: Instant, zone: ZoneId): Slot? {
        val startDate = LocalDate.ofInstant(enrolledAt, zone)
        var day = maxOf(1, dayIndex(enrolledAt, after, zone) ?: 1)

        while (day <= totalDays) {
            val phase = phaseFor(day)
            if (phase != null) {
                val date = startDate.plusDays(day.toLong())
                for (slot in phase.slots) {
                    val candidate = LocalDateTime.of(date, slot).atZone(zone).toInstant()
                    if (candidate.isAfter(after)) {
                        return Slot(candidate, day, phase.label, totalDays)
                    }
                }
            }
            day++
        }
        return null
    }

    /** All slots for one day. Used by the tests and by the dashboard's `SUIVI` panel. */
    fun slotsOn(enrolledAt: Instant, day: Int, zone: ZoneId): List<Instant> {
        val phase = phaseFor(day) ?: return emptyList()
        val date = LocalDate.ofInstant(enrolledAt, zone).plusDays(day.toLong())
        return phase.slots.map { LocalDateTime.of(date, it).atZone(zone).toInstant() }
    }

    /** Days of the programme that carry a clinical appointment rather than a call. */
    fun clinicalEventDays(protocol: JSONObject): List<Int> =
        protocol.getJSONArray("clinical_events").let { arr ->
            (0 until arr.length()).map { arr.getJSONObject(it).getInt("day") }.distinct().sorted()
        }

    /**
     * Enrolment date from a discharge date.
     *
     * Separate because the two are not the same: discharge is day 0, and the programme runs
     * from the next day. Keeping them distinct in the type stops an off-by-one that would put
     * the first call on the day of surgery.
     */
    fun enrolledFromDischarge(dischargeDate: LocalDate, zone: ZoneId): Instant =
        dischargeDate.atStartOfDay(zone).toInstant()
}
