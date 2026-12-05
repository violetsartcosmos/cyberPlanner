export const medicationScheduleFrequencies = [
  "daily",
  "every_other_day",
  "weekly",
  "interval",
] as const;

/** Supported recurrence modes for medication schedules. */
export type MedicationScheduleFrequency = (typeof medicationScheduleFrequencies)[number];

/** Check whether a persisted value is a supported medication frequency.
 * @param value - Frequency value read from storage or an external request.
 * @returns Whether the value belongs to the supported frequency set.
 */
export function isMedicationScheduleFrequency(
  value: string,
): value is MedicationScheduleFrequency {
  return medicationScheduleFrequencies.some((frequency) => frequency === value);
}

/** Input required to create a medication schedule. */
export type MedicationScheduleInput = {
  medicationId: string;
  name: string;
  frequency: MedicationScheduleFrequency;
  intervalMinutes: number | null;
  durationMinutes: number;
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

/** One imported medication and its persisted refill/alarm configuration. */
export type Medication = {
  id: string;
  sourceKey: string;
  displayName: string;
  medicalName: string;
  dosageText: string;
  instructions: string;
  sourceNotes: string;
  critical: boolean;
  active: boolean;
  reviewRequired: boolean;
  refill: {
    quantityOnHand: number;
    refillBy: string | null;
    refillsRemaining: number | null;
  } | null;
  schedules: MedicationSchedule[];
};

/** One local-time medication alarm with Google notification mirroring. */
export type MedicationSchedule = {
  id: string;
  name: string;
  frequency: MedicationScheduleFrequency;
  intervalMinutes: number | null;
  durationMinutes: number;
  repeatDays: number[];
  localTime: string;
  timeZone: string;
  startDate: string;
  endDate: string | null;
  severity: number;
  recheckMinutes: number;
  sound: string;
  enabled: boolean;
  googleEventId: string | null;
};

/** A scheduled medication occurrence that is waiting for a response. */
export type MedicationReminder = {
  id: string;
  medicationId: string;
  scheduleId: string;
  scheduledAt: string;
  severity: number;
  snoozedUntil: string | null;
  medication: {
    displayName: string;
    dosageText: string;
    critical: boolean;
  };
  schedule: {
    recheckMinutes: number;
    severity: number;
    sound: string;
  };
};
