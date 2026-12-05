import type { Prisma } from "../generated/prisma/client";
import { Temporal } from "@js-temporal/polyfill";
import {
  isMedicationScheduleFrequency,
  type MedicationScheduleInput,
} from "../../shared/planner/medications";
import { medicationRecurrenceRule } from "./calendar";
import { getDatabase, serializableTransaction } from "../db/client";
import { getGoogleCalendarClient } from "../google/service";

const minute = 60_000;
const criticalMinute = 60;

type MedicationSchedule = Prisma.MedicationScheduleGetPayload<{
  include: { medication: { select: { active: true; reviewRequired: true } } };
}>;

export type { MedicationScheduleInput } from "../../shared/planner/medications";

/**
 * Find the calendar date for a date and time in a specific time zone.
 * @param value - Date and time to check.
 * @param timeZone - Time zone to use when reading the date.
 * @returns The year, month, and day in that time zone.
 */
function dateInTimeZone(value: Date, timeZone: string) {
  return Temporal.Instant.fromEpochMilliseconds(value.getTime())
    .toZonedDateTimeISO(timeZone)
    .toPlainDate();
}

/**
 * Turn a schedule's date and local time into a JavaScript date.
 * @param date - Day of the reminder.
 * @param localTime - Time shown on the clock for the reminder.
 * @param timeZone - Time zone where that clock time applies.
 * @returns The reminder's date and time, ready to compare or save.
 */
function localTimeToDate(date: Temporal.PlainDate, localTime: string, timeZone: string) {
  // In Chicago, when clocks skip 2:30 AM, Temporal uses 3:30 AM. For repeated times, it uses the first.
  const scheduledTime = Temporal.ZonedDateTime.from(`${date}T${localTime}[${timeZone}]`);
  return new Date(scheduledTime.epochMilliseconds);
}

/**
 * Determine whether a weekly schedule applies to a calendar date.
 * @param date - Calendar date to check.
 * @param repeatDays - Selected weekdays, with Monday as 0 and Sunday as 6.
 * @returns Whether the schedule applies on that date.
 */
function appliesToDay(date: Temporal.PlainDate, repeatDays: number[]) {
  // Temporal numbers Monday as 1, but repeatDays stores Monday as 0.
  // Subtract 1 so the weekday matches the numbers saved in repeatDays.
  const weekday = date.dayOfWeek - 1;
  return repeatDays.includes(weekday);
}

/**
 * Find the reminder times for one medication schedule.
 * @param schedule - The medication schedule and whether the medication is active.
 * @param from - Earliest date and time to include.
 * @param until - Latest date and time to include.
 * @returns Reminder dates and times between from and until, including both boundaries.
 */
export function medicationTimes(schedule: MedicationSchedule, from: Date, until: Date) {
  if (!schedule.medication.active || schedule.medication.reviewRequired || !schedule.enabled) {
    return [];
  }
  // Prisma reads a saved date such as January 2 as midnight UTC.
  // Reading that time in Chicago would give January 1, so use UTC to keep the saved date.
  const startDate = dateInTimeZone(schedule.startDate, "UTC");
  const endDate = schedule.endDate ? dateInTimeZone(schedule.endDate, "UTC") : null;
  if (schedule.frequency === "interval") {
    if (!schedule.intervalMinutes) return [];
    // Intervals count actual minutes between reminders, even when daylight saving changes the clock.
    const firstReminder = localTimeToDate(startDate, schedule.localTime, schedule.timeZone);
    const firstReminderTime = Temporal.Instant.fromEpochMilliseconds(firstReminder.getTime());
    const requestedStart = Temporal.Instant.fromEpochMilliseconds(from.getTime());
    const elapsedMinutes = firstReminderTime.until(requestedStart).total("minutes");
    // For a 9:00 start repeating every 10 minutes, a range starting at 9:05 begins with 9:10.
    let intervalsFromStart = Math.ceil(elapsedMinutes / schedule.intervalMinutes);
    // A range starting before the schedule gives a negative count.
    // Use 0 so we start with the first reminder instead of creating earlier ones.
    if (intervalsFromStart < 0) intervalsFromStart = 0;
    const times: Date[] = [];
    for (
      let scheduledAt = firstReminderTime.add({ minutes: intervalsFromStart * schedule.intervalMinutes });
      scheduledAt.epochMilliseconds <= until.getTime();
      scheduledAt = scheduledAt.add({ minutes: schedule.intervalMinutes })
    ) {
      times.push(new Date(scheduledAt.epochMilliseconds));
    }
    return times;
  }

  const firstDate = dateInTimeZone(from, schedule.timeZone);
  const lastDate = dateInTimeZone(until, schedule.timeZone);
  const times: Date[] = [];
  for (let date = firstDate; Temporal.PlainDate.compare(date, lastDate) <= 0; date = date.add({ days: 1 })) {
    if (Temporal.PlainDate.compare(date, startDate) < 0) continue;
    if (endDate && Temporal.PlainDate.compare(date, endDate) > 0) continue;
    // For every other day, keep day 0 (the start date), day 2, day 4, and so on.
    if (
      schedule.frequency === "every_other_day"
      && startDate.until(date).days % 2 !== 0
    ) continue;
    if (schedule.frequency === "weekly" && !appliesToDay(date, schedule.repeatDays)) continue;
    const scheduledAt = localTimeToDate(date, schedule.localTime, schedule.timeZone);
    if (scheduledAt >= from && scheduledAt <= until) times.push(scheduledAt);
  }
  return times;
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
    include: { medication: { select: { active: true, reviewRequired: true } } },
  });
  const occurrences = schedules.flatMap((schedule) =>
    medicationTimes(schedule, from, until).map((scheduledAt) => ({
      medicationId: schedule.medicationId,
      scheduleId: schedule.id,
      scheduledAt,
      severity: schedule.severity,
      nextCheckAt: scheduledAt,
    }))
  );
  if (!occurrences.length) return 0;
  const result = await getDatabase().medicationOccurrence.createMany({
    data: occurrences, skipDuplicates: true,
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
 * @returns Occurrences ready for browser, email, and persistent alert delivery.
 */
export async function getDueMedicationReminders(now = new Date()) {
  return getDatabase().medicationOccurrence.findMany({
    where: {
      acknowledgedAt: null,
      nextCheckAt: { lte: now },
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
    }))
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
  if (!isMedicationScheduleFrequency(schedule.frequency)) {
    throw new Error("The medication alarm has an invalid frequency.");
  }
  const startTime = localTimeToDate(
    dateInTimeZone(schedule.startDate, "UTC"),
    schedule.localTime,
    schedule.timeZone,
  );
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
