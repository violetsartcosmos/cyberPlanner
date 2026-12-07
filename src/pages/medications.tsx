import { useFetcher, useLoaderData } from "react-router";
import { useState } from "react";
import { Temporal } from "@js-temporal/polyfill";
import type { Medication } from "../../shared/planner/medications";
import {
  createMedicationScheduleAction,
  medicationAction,
  medicationScheduleAction,
  medicationsLoader,
} from "@/features/medications/services/medication-route";

const medicationWeekdays = [
  { value: 0, label: "S" },
  { value: 1, label: "M" },
  { value: 2, label: "T" },
  { value: 3, label: "W" },
  { value: 4, label: "T" },
  { value: 5, label: "F" },
  { value: 6, label: "S" },
] as const;

/**
 * Render the private medication review and alarm schedule page.
 * @returns Medication cards with review and schedule controls.
 */
export default function MedicationsPage() {
  const medications = useLoaderData<typeof medicationsLoader>();
  return (
    <main className="medications-page">
      <header className="medications-heading">
        <h1>Medication alarms</h1>
        <p>Review the photographed label, then create and enable a local schedule.</p>
      </header>
      <div className="medication-grid">
        {medications.map((medication) => (
          <MedicationCard key={medication.id} medication={medication} />
        ))}
      </div>
    </main>
  );
}

/**
 * Render one imported medication's private review fields.
 * @param props - Medication data from the page loader.
 * @returns A review card and disabled-by-default schedule.
 */
function MedicationCard({ medication }: { medication: Medication }) {
  const reviewFetcher = useFetcher<typeof medicationAction>();
  const scheduleFetcher = useFetcher<typeof createMedicationScheduleAction>();
  const scheduleStartDate = Temporal.Now.zonedDateTimeISO("America/Chicago").toPlainDate().toString();
  const [repeatIndefinitely, setRepeatIndefinitely] = useState(false);
  return (
    <section className={`medication-card ${medication.critical ? "critical" : ""}`}>
      <div className="medication-card-heading">
        <div>
          <h2>{medication.displayName}</h2>
          <p>{medication.medicalName} · {medication.dosageText}</p>
        </div>
        <span className="medication-review-state">
          {medication.reviewRequired ? "Review required" : "Reviewed"}
        </span>
      </div>
      <p>{medication.instructions}</p>
      {medication.refill && (
        <p className="medication-stock">
          {medication.refill.quantityOnHand} on hand
          {medication.refill.refillBy && ` · refill by ${medication.refill.refillBy.slice(0, 10)}`}
        </p>
      )}
      {reviewFetcher.data && (
        <p className="profile-note">
          {reviewFetcher.data.status < 400 ? "Medication review saved." : "Could not save medication review."}
        </p>
      )}
      <reviewFetcher.Form method="patch" action={`/medications/${medication.id}`}>
        <input type="hidden" name="reviewed" value="true" />
        <label className="medication-check">
          <input
            type="checkbox"
            name="critical"
            value="true"
            defaultChecked={medication.critical}
          />
          Treat missed doses as critical
        </label>
        <button className="planner-button" type="submit">Confirm label</button>
      </reviewFetcher.Form>
      <scheduleFetcher.Form
        method="post"
        action="/medications/schedules"
        className="medication-schedule-form"
      >
        <input type="hidden" name="medicationId" value={medication.id} />
        <input type="hidden" name="name" value={`${medication.displayName} dose`} />
        <input type="hidden" name="startDate" value={scheduleStartDate} />
        {scheduleFetcher.data && (
          <p className="profile-note" role="status">
            {scheduleFetcher.data.status < 400
              ? "Medication schedule saved."
              : scheduleFetcher.data.error ?? "Could not save medication schedule."}
          </p>
        )}
        <label>
          Time
          <input type="time" name="localTime" defaultValue="06:00" required />
        </label>
        <label className="medication-check">
          <input
            type="checkbox"
            name="repeatIndefinitely"
            value="true"
            checked={repeatIndefinitely}
            onChange={(event) => setRepeatIndefinitely(event.target.checked)}
          />
          Repeat indefinitely
        </label>
        <label>
          Repeat through
          <input
            type="date"
            name="endDate"
            min={scheduleStartDate}
            required={!repeatIndefinitely}
            disabled={repeatIndefinitely}
          />
        </label>
        <label>
          Event duration (minutes)
          <input type="number" name="durationMinutes" min="1" step="1" defaultValue="10" required />
        </label>
        <label>
          Frequency
          <select name="frequency" defaultValue="daily">
            <option value="daily">Daily</option>
            <option value="every_other_day">Every other day</option>
            <option value="weekly">Selected weekdays</option>
            <option value="interval">Every N minutes</option>
          </select>
        </label>
        <label>
          Interval minutes
          <input type="number" name="intervalMinutes" min="15" defaultValue="480" />
        </label>
        <label>
          Recheck minutes
          <input type="number" name="recheckMinutes" min="1" max="120" defaultValue="15" />
        </label>
        <fieldset className="medication-weekdays">
          <legend>Weekly days</legend>
          {medicationWeekdays.map((weekday) => (
            <label key={weekday.value}>
              <input type="checkbox" name="repeatDays" value={weekday.value} />
              {weekday.label}
            </label>
          ))}
        </fieldset>
        <button className="planner-button" type="submit" disabled={medication.reviewRequired}>
          Add disabled schedule
        </button>
      </scheduleFetcher.Form>
      <div className="medication-schedules">
        {medication.schedules.length
          ? medication.schedules.map((schedule) => (
            <MedicationScheduleRow key={schedule.id} schedule={schedule} />
          ))
          : <p className="profile-note">No alarm schedule yet.</p>}
      </div>
    </section>
  );
}

/**
 * Render enable, disable, and Google Calendar controls for one schedule.
 * @param props - Persisted medication schedule.
 * @returns Schedule state and activation form.
 */
function MedicationScheduleRow({ schedule }: {
  schedule: Medication["schedules"][number];
}) {
  const fetcher = useFetcher<typeof medicationScheduleAction>();
  return (
    <fetcher.Form
      method="patch"
      action={`/medications/schedules/${schedule.id}`}
      className="medication-schedule"
    >
      <div>
        <strong>{schedule.name}</strong>
        <span>
          {schedule.localTime} · {schedule.enabled ? "enabled" : "disabled"}
          {schedule.endDate
            ? ` · through ${schedule.endDate.slice(0, 10)}`
            : " · indefinitely"}
          {` · ${schedule.durationMinutes} min`}
        </span>
      </div>
      <input type="hidden" name="enabled" value={String(!schedule.enabled)} />
      <label className="medication-check">
        <input type="checkbox" name="google" value="true" />
        Google Calendar
      </label>
      <button className="planner-button" type="submit">
        {schedule.enabled ? "Disable" : "Enable"}
      </button>
      {fetcher.data && fetcher.data.status >= 400 && (
        <p className="profile-note" role="alert">
          {fetcher.data.error ?? "Could not update medication schedule."}
        </p>
      )}
    </fetcher.Form>
  );
}
