/** The shared Monday-first weekday definitions used by planner features. */
export const weekdayDefinitions = [
  { name: "monday", shortLabel: "Mon", compactLabel: "M", recurrenceCode: "MO" },
  { name: "tuesday", shortLabel: "Tue", compactLabel: "T", recurrenceCode: "TU" },
  { name: "wednesday", shortLabel: "Wed", compactLabel: "W", recurrenceCode: "WE" },
  { name: "thursday", shortLabel: "Thu", compactLabel: "T", recurrenceCode: "TH" },
  { name: "friday", shortLabel: "Fri", compactLabel: "F", recurrenceCode: "FR" },
  { name: "saturday", shortLabel: "Sat", compactLabel: "S", recurrenceCode: "SA" },
  { name: "sunday", shortLabel: "Sun", compactLabel: "S", recurrenceCode: "SU" },
] as const;

export type WeekdayDefinition = (typeof weekdayDefinitions)[number];
export type Weekday = WeekdayDefinition["name"];

export const weekdays = weekdayDefinitions.map((weekday) => weekday.shortLabel);
export const weekdayNames = weekdayDefinitions.map((weekday) => weekday.name);

/** Find one shared weekday definition by its Monday-first index.
 * @param index - Monday-first weekday index from zero to six.
 * @returns The matching weekday definition.
 */
export function weekdayDefinition(index: number): WeekdayDefinition {
  const weekday = weekdayDefinitions[index];
  if (!weekday) throw new Error("Invalid weekday index.");
  return weekday;
}
