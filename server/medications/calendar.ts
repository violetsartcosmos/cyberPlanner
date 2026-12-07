import type { MedicationSchedule } from "../generated/prisma/client";

/** Stored fields used to build a Calendar recurrence rule. */
type MedicationRecurrence = Pick<MedicationSchedule, "frequency" | "intervalMinutes" | "repeatDays" | "endDate">;

const weekdays = ["SU", "MO", "TU", "WE", "TH", "FR", "SA"];

/** Build one Google Calendar recurrence rule for a medication schedule.
 * @param schedule - Recurrence and end-date fields from the persisted schedule.
 * @returns The Google Calendar RRULE value.
 */
export function medicationRecurrenceRule(schedule: MedicationRecurrence): string {
  let recurrence;
  if (schedule.frequency === "daily") {
    recurrence = "RRULE:FREQ=DAILY";
  } else if (schedule.frequency === "every_other_day") {
    recurrence = "RRULE:FREQ=DAILY;INTERVAL=2";
  } else if (schedule.frequency === "weekly") {
    recurrence = `RRULE:FREQ=WEEKLY;BYDAY=${schedule.repeatDays.map((weekday) => weekdays[weekday]).join(",")}`;
  } else {
    recurrence = `RRULE:FREQ=MINUTELY;INTERVAL=${schedule.intervalMinutes}`;
  }
  if (schedule.endDate) {
    recurrence += `;UNTIL=${schedule.endDate.toISOString().slice(0, 10).replaceAll("-", "")}T235959Z`;
  }
  return recurrence;
}
