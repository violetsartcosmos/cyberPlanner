import type { ActionFunctionArgs, LoaderFunctionArgs } from "react-router";
import type { Medication, MedicationSchedule } from "../../../../shared/planner/medications";

/**
 * Load the medication review and schedule page.
 * @param args - Cancellable React Router loader request.
 * @returns Imported medications with refill and alarm data.
 */
export async function medicationsLoader({ request }: LoaderFunctionArgs): Promise<Medication[]> {
  const response = await fetch("/api/medications", { signal: request.signal });
  if (!response.ok) throw new Error(`Could not load medications (${response.status}).`);
  return await response.json() as Medication[];
}

/**
 * Review a medication without modifying its imported label values.
 * @param args - React Router action containing the medication ID and review state.
 * @returns The API status and message.
 */
export async function medicationAction({ request, params }: ActionFunctionArgs) {
  const form = await request.formData();
  const response = await fetch(`/api/medications/${params.id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      reviewed: form.get("reviewed") === "true",
      critical: form.get("critical") === "true",
    }),
    signal: request.signal,
  });
  const result = await response.json();
  return { status: response.status, ...result };
}

/**
 * Create one disabled-by-default medication schedule.
 * @param args - React Router action containing schedule form fields.
 * @returns The API result for the caller's notification.
 */
export async function createMedicationScheduleAction({ request }: ActionFunctionArgs) {
  const form = await request.formData();
  const repeatIndefinitely = form.get("repeatIndefinitely") === "true";
  const endDate = String(form.get("endDate") ?? "");
  if (!repeatIndefinitely && !endDate) {
    return { status: 400, error: "Choose an end date or select repeat indefinitely." };
  }
  const body = {
    medicationId: String(form.get("medicationId")),
    name: String(form.get("name") ?? "Medication alarm"),
    frequency: String(form.get("frequency")) as MedicationSchedule["frequency"],
    intervalMinutes: form.get("frequency") === "interval"
      ? Number(form.get("intervalMinutes"))
      : null,
    durationMinutes: Number(form.get("durationMinutes")),
    repeatDays: form.getAll("repeatDays").map(Number),
    localTime: String(form.get("localTime")),
    timeZone: "America/Chicago",
    startDate: String(form.get("startDate")),
    endDate: repeatIndefinitely ? null : endDate,
    severity: 1,
    recheckMinutes: Number(form.get("recheckMinutes")),
    sound: "default",
    enabled: false,
  };
  const response = await fetch("/api/medications/schedules", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: request.signal,
  });
  const result = await response.json();
  return { status: response.status, ...result };
}

/**
 * Enable or disable a medication schedule and optionally mirror it to Calendar.
 * @param args - React Router action containing schedule ID and requested state.
 * @returns The HTTP status and operation message.
 */
export async function medicationScheduleAction({ request, params }: ActionFunctionArgs) {
  const form = await request.formData();
  const response = await fetch(`/api/medications/schedules/${params.id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ enabled: form.get("enabled") === "true" }),
    signal: request.signal,
  });
  let result = await response.json();
  if (response.ok && form.get("enabled") === "true" && form.get("google") === "true") {
    const googleResponse = await fetch(`/api/medications/schedules/${params.id}/google`, {
      method: "POST",
      signal: request.signal,
    });
    result = await googleResponse.json();
    return { status: googleResponse.status, ...result };
  }
  return { status: response.status, ...result };
}
