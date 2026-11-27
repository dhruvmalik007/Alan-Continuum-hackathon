package fr.alan.patient.subsystem.followup

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.time.Instant
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneId

/**
 * The follow-up calendar, held to the ALD / PRADO protocol.
 *
 * Calendar arithmetic is where off-by-one bugs live, and here an off-by-one means either a
 * patient who is never called on the day she most needs it, or one called on the afternoon of
 * her own surgery. So the boundaries are pinned explicitly: day 0, day 1, day 7, day 8, day 30,
 * day 31.
 */
class FollowUpScheduleTest {

    private val zone: ZoneId = ZoneId.of("Europe/Paris")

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
        throw AssertionError("ald_prado.v1.json not found. Tried: ${candidates.joinToString()}")
    }

    /** Discharge on Monday 5 January 2026 at 00:00 Paris. */
    private val discharge: Instant =
        LocalDate.of(2026, 1, 5).atStartOfDay(zone).toInstant()

    private fun schedule() = FollowUpSchedule(protocol())

    @Test
    fun theFirstCallIsTheDayAfterDischarge() {
        // Day 0 is the discharge day itself. A call on the afternoon of surgery would be wrong.
        val first = schedule().nextDue(discharge, discharge, zone)
        assertNotNull(first)
        assertEquals(1, first!!.dayIndex)
        assertEquals(Instant.parse("2026-01-06T08:30:00Z"), first.at) // 09:30 Paris = 08:30 UTC
    }

    @Test
    fun thereAreTwoCheckInsADayAt0930And1830() {
        val slots = schedule().slotsOn(discharge, 3, zone)
        assertEquals(2, slots.size)
        assertEquals(LocalTime.of(9, 30), slots[0].atZone(zone).toLocalTime())
        assertEquals(LocalTime.of(18, 30), slots[1].atZone(zone).toLocalTime())
    }

    @Test
    fun afterTheMorningSlotTheNextOneIsTheEvening() {
        val morning = Instant.parse("2026-01-06T08:35:00Z") // 09:35 Paris, just after 09:30
        val next = schedule().nextDue(discharge, morning, zone)
        assertNotNull(next)
        assertEquals(1, next!!.dayIndex)
        assertEquals(LocalTime.of(18, 30), next.at.atZone(zone).toLocalTime())
    }

    @Test
    fun afterTheEveningSlotTheNextOneIsTomorrowMorning() {
        val evening = Instant.parse("2026-01-06T17:35:00Z") // 18:35 Paris
        val next = schedule().nextDue(discharge, evening, zone)
        assertNotNull(next)
        assertEquals(2, next!!.dayIndex)
        assertEquals(LocalTime.of(9, 30), next.at.atZone(zone).toLocalTime())
    }

    @Test
    fun daySevenIsTheLastDayOfTheAcutePhase() {
        val schedule = schedule()
        val phase = schedule.phaseFor(7)
        assertNotNull(phase)
        assertEquals(7, phase!!.toDay)
    }

    @Test
    fun dayEightMovesToTheConsolidationPhase() {
        val schedule = schedule()
        val acute = schedule.phaseFor(7)!!
        val consolidation = schedule.phaseFor(8)!!
        assertTrue("phase must change at day 8", acute.label != consolidation.label)
        assertEquals(8, consolidation.fromDay)
    }

    @Test
    fun dayThirtyStillHasCalls() {
        val schedule = schedule()
        val slots = schedule.slotsOn(discharge, 30, zone)
        assertEquals(2, slots.size)
    }

    @Test
    fun dayThirtyOneIsOutsideTheProgramme() {
        assertNull(schedule().slotsOn(discharge, 31, zone).firstOrNull())
    }

    @Test
    fun dayZeroIsNotAProgrammeDayButStillHasAFutureSlot() {
        // Enrolled today: `dayIndex` is null (day 0 is the discharge day, not a follow-up day),
        // but a slot must still exist so the UI can say "first call tomorrow". Hiding the panel
        // on day 0 left a patient with no indication anything was scheduled.
        val schedule = schedule()
        assertNull("day 0 is not a programme day", schedule.dayIndex(discharge, discharge, zone))
        val next = schedule.nextDue(discharge, discharge, zone)
        assertNotNull("day 0 must still produce a future slot", next)
        assertEquals(1, next!!.dayIndex)
    }

    @Test
    fun theProgrammeEndsRatherThanSchedulingForever() {
        // A patient enrolled long ago must not get a slot. Otherwise the worker re-arms for a
        // date that already passed and fires on every boot.
        val longAfter = discharge.plusSeconds(60L * 24 * 3600)
        assertNull(schedule().nextDue(discharge, longAfter, zone))
    }

    @Test
    fun aPhoneOffForThreeDaysSchedulesTheNextRealSlot() {
        // Not a slot in the past that fires immediately and then repeats.
        //
        // 8 Jan 12:00 UTC is 13:00 in Paris, so day 3's 09:30 slot has already passed and the
        // next real one is 18:30 the same day — not day 4. The assertion is on "in the future
        // and on the right day", which is the property that matters; pinning the exact day
        // made the test depend on the hour it ran at.
        val threeDaysLater = Instant.parse("2026-01-08T12:00:00Z")
        val next = schedule().nextDue(discharge, threeDaysLater, zone)
        assertNotNull(next)
        assertTrue("must be in the future", next!!.at.isAfter(threeDaysLater))
        assertEquals(3, next.dayIndex)
        assertEquals(LocalTime.of(18, 30), next.at.atZone(zone).toLocalTime())
    }

    @Test
    fun theSlotCarriesItsDayAndTotalSoTheMessageCanNameThem() {
        val next = schedule().nextDue(discharge, discharge, zone)!!
        assertEquals(30, next.totalDays)
        assertTrue(next.phaseLabel.contains("aiguë", ignoreCase = true))
    }

    @Test
    fun theClinicalEventDaysComeFromTheProtocol() {
        val days = schedule().clinicalEventDays(protocol())
        assertTrue("GP review is day 7", days.contains(7))
    }

    @Test
    fun theSlotTimesAreNotHardcoded() {
        // The protocol is the single source of truth. Changing it must change the schedule.
        val modified = protocol()
        val phases = modified.getJSONArray("phases")
        phases.getJSONObject(0).put("slots", org.json.JSONArray().put("07:15"))
        val custom = FollowUpSchedule(modified)

        val firstSlot = custom.slotsOn(discharge, 1, zone).first()
        assertEquals(LocalTime.of(7, 15), firstSlot.atZone(zone).toLocalTime())
    }
}
