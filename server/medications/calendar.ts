import type { MedicationScheduleFrequency } from "../../shared/planner/medications";
type MedicationRecurrence = {
  frequency: MedicationScheduleFrequency;
  intervalMinutes: number | null;
  repeatDays: number[];
  endDate: Date | null;
};

/** Build one Google Calendar recurrence rule for a medication schedule.
 * @param schedule - Recurrence and end-date fields from the persisted schedule.
 * @returns The Google Calendar RRULE value.
 */
export function medicationRecurrenceRule(schedule: MedicationRecurrence): string {
  if (schedule.frequency === "interval" && schedule.intervalMinutes === null) {
    throw new Error("Interval schedules require interval minutes.");
  }
  const recurrenceCodes = ["SU", "MO", "TU", "WE", "TH", "FR", "SA"];
  let recurrence = schedule.frequency === "daily"
    ? "RRULE:FREQ=DAILY"
    : schedule.frequency === "every_other_day"
      ? "RRULE:FREQ=DAILY;INTERVAL=2"
      : schedule.frequency === "weekly"
        ? `RRULE:FREQ=WEEKLY;BYDAY=${schedule.repeatDays.map((day) =>
          recurrenceCodes[day] ?? ""
        ).filter(Boolean).join(",")}`
        : `RRULE:FREQ=MINUTELY;INTERVAL=${schedule.intervalMinutes}`;
  if (schedule.endDate) {
    recurrence += `;UNTIL=${schedule.endDate.toISOString().slice(0, 10).replaceAll("-", "")}T235959Z`;
  }
  return recurrence;
}
