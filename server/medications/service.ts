import type { Prisma } from "../generated/prisma/client";
import { getDatabase, serializableTransaction } from "../db/client";
import { getGoogleCalendarClient } from "../google/service";

const minute = 60_000;
const criticalMinute = 60;

type MedicationSchedule = Prisma.MedicationScheduleGetPayload<{
  include: { medication: { select: { active: true; reviewRequired: true } } };
}>;

export type MedicationScheduleInput = {
  medicationId: string;
  name: string;
  frequency: "daily" | "every_other_day" | "weekly" | "interval";
  intervalMinutes: number | null;
  repeatDays: number[];
  localTime: string;
  timeZone: string;
  startDate: string;
  endDate: string | null;
  severity: number;
  recheckMinutes: number;
  sound: string;
  enabled: boolean;
};

/** Read a local calendar date in an IANA time zone. */
function dateInTimeZone(value: Date, timeZone: string) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone, year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(value);
  const part = (type: Intl.DateTimeFormatPartTypes) =>
    parts.find((entry) => entry.type === type)?.value;
  return `${part("year")}-${part("month")}-${part("day")}`;
}

/** Convert a local schedule wall time to an instant, accounting for time-zone offset. */
function localTimeToInstant(date: string, localTime: string, timeZone: string) {
  const [year, month, day] = date.split("-").map(Number);
  const [hour, minutePart] = localTime.split(":").map(Number);
  const wallTime = Date.UTC(year, month - 1, day, hour, minutePart);
  let instant = wallTime;
  for (let attempt = 0; attempt < 3; attempt++) {
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone,
      year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23",
    }).formatToParts(new Date(instant));
    const part = (type: Intl.DateTimeFormatPartTypes) =>
      Number(parts.find((entry) => entry.type === type)?.value);
    const represented = Date.UTC(
      part("year"), part("month") - 1, part("day"), part("hour"), part("minute"),
    );
    const corrected = wallTime - (represented - instant);
    if (corrected === instant) break;
    instant = corrected;
  }
  return new Date(instant);
}

/** Add calendar days without allowing a daylight-saving offset to change the local date. */
function addDateDays(date: string, days: number) {
  const [year, month, day] = date.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day + days)).toISOString().slice(0, 10);
}

/** Determine whether a weekly schedule applies to a calendar date. */
function appliesToDay(date: string, repeatDays: number[]) {
  const [year, month, day] = date.split("-").map(Number);
  const weekday = (new Date(Date.UTC(year, month - 1, day)).getUTCDay() + 6) % 7;
  return repeatDays.includes(weekday);
}

/**
 * Build the wall-clock occurrences for one medication schedule.
 * @param schedule - Persisted schedule and active medication state.
 * @param from - Earliest instant to materialize.
 * @param until - Latest instant to materialize.
 * @returns Scheduled instants inside the requested range.
 */
export function medicationTimes(schedule: MedicationSchedule, from: Date, until: Date) {
  if (!schedule.medication.active || schedule.medication.reviewRequired || !schedule.enabled) {
    return [];
  }
  const startDate = schedule.startDate.toISOString().slice(0, 10);
  const endDate = schedule.endDate?.toISOString().slice(0, 10) ?? null;
  const anchor = localTimeToInstant(startDate, schedule.localTime, schedule.timeZone);
  if (schedule.frequency === "interval") {
    if (!schedule.intervalMinutes) return [];
    const interval = schedule.intervalMinutes * minute;
    const firstStep = Math.max(0, Math.floor((from.getTime() - anchor.getTime()) / interval));
    const times: Date[] = [];
    for (
      let scheduledAt = new Date(anchor.getTime() + firstStep * interval);
      scheduledAt <= until;
      scheduledAt = new Date(scheduledAt.getTime() + interval)
    ) {
      if (scheduledAt >= from) times.push(scheduledAt);
    }
    return times;
  }

  const firstDate = dateInTimeZone(from, schedule.timeZone);
  const lastDate = dateInTimeZone(until, schedule.timeZone);
  const times: Date[] = [];
  for (let date = firstDate; date <= lastDate; date = addDateDays(date, 1)) {
    if (date < startDate || (endDate && date > endDate)) continue;
    if (
      schedule.frequency === "every_other_day"
      && (new Date(`${date}T00:00:00.000Z`).getTime()
        - new Date(`${startDate}T00:00:00.000Z`).getTime()) / (24 * 60 * minute) % 2 !== 0
    ) continue;
    if (schedule.frequency === "weekly" && !appliesToDay(date, schedule.repeatDays)) continue;
    const scheduledAt = localTimeToInstant(date, schedule.localTime, schedule.timeZone);
    if (scheduledAt >= from && scheduledAt <= until) times.push(scheduledAt);
  }
  return times;
}

/**
 * Materialize future schedule occurrences without duplicate inserts.
 * @param from - Start of the worker's occurrence window.
 * @param until - End of the worker's occurrence window.
 * @returns Number of newly materialized occurrences.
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
 * @param scheduledAt - Occurrence's scheduled instant.
 * @param now - Current worker time.
 * @returns Severity one, two, or three.
 */
export function medicationSeverity(
  initialSeverity: number,
  recheckMinutes: number,
  scheduledAt: Date,
  now: Date,
) {
  const elapsedMinutes = Math.max(0, (now.getTime() - scheduledAt.getTime()) / minute);
  if (elapsedMinutes >= criticalMinute) return 3;
  if (elapsedMinutes >= recheckMinutes) return Math.max(2, initialSeverity);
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
      await client.medicationRefill.update({
        where: { medicationId },
        data: {
          quantityOnHand: Math.max(0, medication.refill.quantityOnHand - doseQuantity),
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
  const startInstant = localTimeToInstant(
    schedule.startDate.toISOString().slice(0, 10),
    schedule.localTime,
    schedule.timeZone,
  );
  const weekdayCodes = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"];
  let recurrence = schedule.frequency === "daily"
    ? "RRULE:FREQ=DAILY"
    : schedule.frequency === "every_other_day"
      ? "RRULE:FREQ=DAILY;INTERVAL=2"
    : schedule.frequency === "weekly"
      ? `RRULE:FREQ=WEEKLY;BYDAY=${schedule.repeatDays.map((day) => weekdayCodes[day]).join(",")}`
      : `RRULE:FREQ=MINUTELY;INTERVAL=${schedule.intervalMinutes}`;
  if (schedule.endDate) {
    recurrence += `;UNTIL=${schedule.endDate.toISOString().slice(0, 10).replaceAll("-", "")}T235959Z`;
  }
  const calendar = await getGoogleCalendarClient();
  const created = await calendar.events.insert({
    calendarId: "primary",
    requestBody: {
      summary: `Take ${schedule.medication.displayName}`,
      description: `${schedule.medication.dosageText}\n${schedule.medication.instructions}`,
      start: { dateTime: startInstant.toISOString(), timeZone: schedule.timeZone },
      end: {
        dateTime: new Date(startInstant.getTime() + 10 * minute).toISOString(),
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
