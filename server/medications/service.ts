import type { MedicationSchedule, Prisma } from "../generated/prisma/client";
import { Temporal } from "@js-temporal/polyfill";
import { Recurrence, type RecurrenceWeekdayToken } from "@rrulenet/recurrence";
import type { MedicationScheduleInput } from "../../shared/planner/medications";
import { medicationRecurrenceRule } from "./calendar";
import { getDatabase, serializableTransaction } from "../db/client";
import { getGoogleCalendarClient } from "../google/service";

const minute = 60_000;
const criticalMinute = 60;
const weekdays: RecurrenceWeekdayToken[] = ["SU", "MO", "TU", "WE", "TH", "FR", "SA"];

export type { MedicationScheduleInput } from "../../shared/planner/medications";

/**
 * Interpret a stored schedule date and clock time in its time zone.
 * @param value - Schedule date stored as midnight UTC.
 * @param localTime - Reminder time on the local clock.
 * @param timeZone - Time zone for the reminder.
 * @returns The scheduled date and time in that time zone.
 */
function dateInTimeZone(value: Date, localTime: string, timeZone: string) {
  // Keep the UTC date stored in the database, then apply the schedule's local time and time zone.
  return Temporal.ZonedDateTime.from(`${value.toISOString().slice(0, 10)}T${localTime}[${timeZone}]`);
}

/**
 * Build occurrence rows for medication schedules.
 * @param schedules - Schedules already filtered for active, reviewed medications.
 * @param from - Earliest date and time to include.
 * @param until - Latest date and time to include.
 * @returns Occurrence rows ready for bulk database insertion.
 */
export function medicationTimes(schedules: MedicationSchedule[], from: Date, until: Date) {
  const occurrences: Prisma.MedicationOccurrenceCreateManyInput[] = [];

  // Process each schedule and add its reminders to the same list.
  for (const schedule of schedules) {
    let recurrence;
    if (schedule.frequency === "interval") {
      // Repeat after the specified number of minutes.
      recurrence = Recurrence.elapsed({
        start: dateInTimeZone(schedule.startDate, schedule.localTime, schedule.timeZone),
        until: schedule.endDate
          ? dateInTimeZone(schedule.endDate, schedule.localTime, schedule.timeZone)
          : undefined,
        every: `PT${schedule.intervalMinutes}M`,
      });
    } else {
      // Daily and weekly schedules repeat on calendar days at the saved local time.
      recurrence = Recurrence.rule({
        start: dateInTimeZone(schedule.startDate, schedule.localTime, schedule.timeZone),
        until: schedule.endDate
          ? dateInTimeZone(schedule.endDate, schedule.localTime, schedule.timeZone)
          : undefined,
        tzid: schedule.timeZone,
        freq: schedule.frequency === "weekly" ? "WEEKLY" : "DAILY",
        // Every other day uses a daily rule that advances two days at a time.
        interval: schedule.frequency === "every_other_day" ? 2 : 1,
        // The saved weekday numbers index the library's Sunday-first weekday codes.
        byDay: schedule.frequency === "weekly"
          ? schedule.repeatDays.map((weekday) => weekdays[weekday])
          : undefined,
      });
    }

    // Add each reminder between from and until, including reminders exactly on either boundary.
    for (const occurrence of recurrence.between(from, until, true)) {
      occurrences.push({
        medicationId: schedule.medicationId,
        scheduleId: schedule.id,
        scheduledAt: new Date(occurrence.epochMilliseconds),
        severity: schedule.severity,
        // The first check is due when the reminder is scheduled.
        nextCheckAt: new Date(occurrence.epochMilliseconds),
      });
    }
  }
  return occurrences;
}

/**
 * Create upcoming medication reminders without adding duplicates.
 * @param from - Earliest date and time to include.
 * @param until - Latest date and time to include.
 * @returns Number of new reminders created.
 */
export async function materializeMedicationOccurrences(from: Date, until: Date) {
  const schedules = await getDatabase().medicationSchedule.findMany({
    where: { enabled: true, medication: { active: true, reviewRequired: false } },
  });

  const result = await getDatabase().medicationOccurrence.createMany({
    data: medicationTimes(schedules, from, until),
    skipDuplicates: true,
  });
  return result.count;
}

/**
 * Calculate an occurrence's reminder intensity from elapsed time.
 * @param initialSeverity - Configured starting severity.
 * @param recheckMinutes - Configured escalation interval.
 * @param scheduledAt - Date and time the reminder was scheduled for.
 * @param now - Current worker time.
 * @returns Severity one, two, or three.
 */
export function medicationSeverity(
  initialSeverity: number,
  recheckMinutes: number,
  scheduledAt: Date,
  now: Date,
) {
  const elapsedMinutes = now > scheduledAt ? (now.getTime() - scheduledAt.getTime()) / minute : 0;
  if (elapsedMinutes >= criticalMinute) return 3;
  if (elapsedMinutes >= recheckMinutes && initialSeverity < 2) return 2;
  return initialSeverity;
}

/**
 * Read and escalate unanswered medication reminders.
 * @param now - Current worker time.
 * @param dueChecksOnly - Whether to limit results to reminders ready for a worker check.
 * @returns Occurrences ready for browser, email, and persistent alert delivery.
 */
export async function getDueMedicationReminders(now = new Date(), dueChecksOnly = true) {
  return getDatabase().medicationOccurrence.findMany({
    where: {
      acknowledgedAt: null,
      scheduledAt: { lte: now },
      ...(dueChecksOnly ? { nextCheckAt: { lte: now } } : {}),
      OR: [{ snoozedUntil: null }, { snoozedUntil: { lte: now } }],
      medication: { active: true },
      schedule: { enabled: true },
    },
    include: {
      medication: { select: { displayName: true, dosageText: true, critical: true } },
      schedule: { select: { recheckMinutes: true, severity: true, sound: true } },
    },
    orderBy: [{ severity: "desc" }, { scheduledAt: "asc" }],
  }).then((occurrences) =>
    occurrences.map((occurrence) => ({
      ...occurrence,
      severity: medicationSeverity(
        occurrence.schedule.severity,
        occurrence.schedule.recheckMinutes,
        occurrence.scheduledAt,
        now,
      ),
    })).sort((first, second) =>
      second.severity - first.severity || first.scheduledAt.getTime() - second.scheduledAt.getTime()
    )
  );
}

/**
 * Record a delivered reminder without duplicating the same channel severity.
 * @param occurrenceId - Reminder occurrence identifier.
 * @param channel - Delivery channel.
 * @param severity - Current escalation level.
 * @returns The persisted delivery record.
 */
export async function recordMedicationDelivery(
  occurrenceId: string,
  channel: "browser" | "email" | "calendar",
  severity: number,
) {
  return getDatabase().medicationDelivery.upsert({
    where: {
      occurrenceId_channel_severity: { occurrenceId, channel, severity },
    },
    create: { occurrenceId, channel, severity },
    update: {},
  });
}

/**
 * Move an unanswered occurrence to its next reminder check.
 * @param occurrenceId - Reminder occurrence identifier.
 * @param severity - Current calculated severity.
 * @param recheckMinutes - Configured escalation interval.
 * @returns Whether the occurrence was advanced.
 */
export async function advanceMedicationOccurrence(
  occurrenceId: string,
  severity: number,
  recheckMinutes: number,
) {
  const nextCheckAt = new Date(Date.now() + recheckMinutes * minute);
  const updated = await getDatabase().medicationOccurrence.updateMany({
    where: { id: occurrenceId, acknowledgedAt: null },
    data: { severity, nextCheckAt, lastNotifiedAt: new Date() },
  });
  return updated.count > 0;
}

/**
 * Record a dose and stop its alarm while decrementing available refill stock.
 * @param medicationId - Medication receiving the dose.
 * @param occurrenceId - Optional alarm occurrence being satisfied.
 * @param quantity - Number of units taken when no refill rule supplies it.
 * @returns The persisted dose record.
 */
export async function recordMedicationDose(
  medicationId: string,
  occurrenceId: string | null,
  quantity: number | null,
) {
  return serializableTransaction(async (client) => {
    const medication = await client.medication.findUnique({
      where: { id: medicationId },
      include: { refill: true },
    });
    if (!medication) throw new Error("That medication no longer exists.");
    if (occurrenceId) {
      const occurrence = await client.medicationOccurrence.findUnique({
        where: { id: occurrenceId },
        include: { dose: true },
      });
      if (!occurrence || occurrence.medicationId !== medicationId) {
        throw new Error("That medication reminder no longer exists.");
      }
      if (occurrence.dose) throw new Error("That medication dose is already recorded.");
    }
    const doseQuantity = quantity ?? medication.refill?.unitsPerDose ?? 1;
    const dose = await client.medicationDose.create({
      data: { medicationId, occurrenceId, quantity: doseQuantity },
    });
    if (medication.refill) {
      const remainingQuantity = medication.refill.quantityOnHand - doseQuantity;
      await client.medicationRefill.update({
        where: { medicationId },
        data: {
          quantityOnHand: remainingQuantity < 0 ? 0 : remainingQuantity,
        },
      });
    }
    if (occurrenceId) {
      await client.medicationOccurrence.update({
        where: { id: occurrenceId },
        data: { acknowledgedAt: dose.takenAt, snoozedUntil: null },
      });
    }
    return dose;
  });
}

/**
 * Snooze an unanswered occurrence and schedule its next reminder check.
 * @param occurrenceId - Reminder occurrence identifier.
 * @param minutes - Number of minutes to postpone the reminder.
 * @returns The updated occurrence.
 */
export async function snoozeMedicationOccurrence(occurrenceId: string, minutes: number) {
  const snoozedUntil = new Date(Date.now() + minutes * minute);
  const occurrence = await getDatabase().medicationOccurrence.updateMany({
    where: { id: occurrenceId, acknowledgedAt: null },
    data: { snoozedUntil, nextCheckAt: snoozedUntil },
  });
  if (!occurrence.count) throw new Error("That medication reminder is no longer active.");
  return getDatabase().medicationOccurrence.findUniqueOrThrow({ where: { id: occurrenceId } });
}

/**
 * Validate and save one editable medication schedule.
 * @param input - Typed schedule fields supplied by the medication page.
 * @returns The created or updated schedule.
 */
export async function saveMedicationSchedule(input: MedicationScheduleInput) {
  const medication = await getDatabase().medication.findUnique({ where: { id: input.medicationId } });
  if (!medication) throw new Error("That medication no longer exists.");
  if (input.enabled && medication.reviewRequired) {
    throw new Error("Review this medication before enabling its alarm.");
  }
  if (input.endDate === undefined) {
    throw new Error("Choose an end date or select repeat indefinitely.");
  }
  if (input.endDate && input.endDate < input.startDate) {
    throw new Error("The end date must be on or after the start date.");
  }
  if (!Number.isInteger(input.durationMinutes) || input.durationMinutes < 1) {
    throw new Error("Medication event duration must be a positive whole number of minutes.");
  }
  return getDatabase().medicationSchedule.create({ data: {
    ...input,
    startDate: new Date(`${input.startDate}T00:00:00.000Z`),
    endDate: input.endDate ? new Date(`${input.endDate}T00:00:00.000Z`) : null,
  } });
}

/**
 * Create a recurring Google Calendar mirror for one enabled medication schedule.
 * @param scheduleId - Local schedule identifier.
 * @returns The Google event ID stored on the schedule.
 */
export async function mirrorMedicationSchedule(scheduleId: string) {
  const schedule = await getDatabase().medicationSchedule.findUnique({
    where: { id: scheduleId },
    include: { medication: true },
  });
  if (!schedule) throw new Error("That medication alarm no longer exists.");
  if (!schedule.enabled || schedule.medication.reviewRequired) {
    throw new Error("Review and enable this medication alarm before mirroring it.");
  }
  const startTime = new Date(dateInTimeZone(
    schedule.startDate, schedule.localTime, schedule.timeZone,
  ).epochMilliseconds);
  const recurrence = medicationRecurrenceRule({
    frequency: schedule.frequency,
    intervalMinutes: schedule.intervalMinutes,
    repeatDays: schedule.repeatDays,
    endDate: schedule.endDate,
  });
  const calendar = await getGoogleCalendarClient();
  const created = await calendar.events.insert({
    calendarId: "primary",
    requestBody: {
      summary: `Take ${schedule.medication.displayName}`,
      description: `${schedule.medication.dosageText}\n${schedule.medication.instructions}`,
      start: { dateTime: startTime.toISOString(), timeZone: schedule.timeZone },
      end: {
        dateTime: new Date(
          startTime.getTime() + schedule.durationMinutes * minute,
        ).toISOString(),
        timeZone: schedule.timeZone,
      },
      recurrence: [recurrence],
      reminders: {
        useDefault: false,
        overrides: [
          { method: "popup", minutes: 30 },
          { method: "popup", minutes: 10 },
          { method: "popup", minutes: 0 },
          { method: "email", minutes: 0 },
        ],
      },
    },
  });
  if (!created.data.id) throw new Error("Google did not return the medication event ID.");
  await getDatabase().medicationSchedule.update({
    where: { id: scheduleId },
    data: { googleEventId: created.data.id },
  });
  return created.data.id;
}
