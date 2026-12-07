import { useCallback, useEffect, useRef, useState } from "react";
import { BellRing, Pill, ShieldAlert } from "lucide-react";
import type { MedicationReminder } from "../../../../shared/planner/medications";

const pollMilliseconds = 30_000;

/**
 * Poll unanswered medication occurrences and present escalating local alarms.
 * @returns Persistent reminder controls and a browser notification arming action.
 */
export function MedicationMonitor() {
  const [reminders, setReminders] = useState<MedicationReminder[]>([]);
  const [armed, setArmed] = useState(false);
  const [error, setError] = useState("");
  const audioContext = useRef<AudioContext | null>(null);
  const delivered = useRef(new Set<string>());

  const loadReminders = useCallback(async () => {
    const response = await fetch("/api/medications/reminders");
    if (!response.ok) {
      setError("Could not load medication reminders.");
      return;
    }
    const nextReminders = await response.json() as MedicationReminder[];
    setReminders(nextReminders);
    if (!armed) return;
    const reminder = nextReminders[0];
    if (!reminder) return;
    // Repeat the alarm at the configured interval and again after a snooze.
    const deliveryKey = `${reminder.id}:${reminder.severity}:${reminder.snoozedUntil}:${Math.floor(
      (Date.now() - new Date(reminder.scheduledAt).getTime()) / (reminder.schedule.recheckMinutes * 60_000),
    )}`;
    if (delivered.current.has(deliveryKey)) return;
    delivered.current.add(deliveryKey);
    if ("Notification" in window && Notification.permission === "granted") {
      new Notification(`Take ${reminder.medication.displayName}`, {
        body: `${reminder.medication.dosageText} · reminder level ${reminder.severity}`,
        requireInteraction: reminder.severity === 3,
        tag: reminder.id,
      });
    }
    const context = audioContext.current;
    if (context) {
      const oscillator = context.createOscillator();
      const gain = context.createGain();
      oscillator.frequency.value = reminder.severity === 3 ? 1100 : 760;
      gain.gain.value = reminder.severity === 3 ? 0.45 : 0.22;
      oscillator.connect(gain);
      gain.connect(context.destination);
      oscillator.start();
      oscillator.stop(context.currentTime + (reminder.severity === 3 ? 2 : 0.8));
    }
    const deliveryResponse = await fetch(`/api/medications/occurrences/${reminder.id}/deliveries`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ channel: "browser", severity: reminder.severity }),
    });
    if (!deliveryResponse.ok) setError("Could not record medication reminder delivery.");
  }, [armed]);

  useEffect(() => {
    loadReminders();
    const interval = window.setInterval(loadReminders, pollMilliseconds);
    return () => window.clearInterval(interval);
  }, [loadReminders]);

  /**
   * Request browser notification permission and initialize user-unlocked audio.
   * @returns No value.
   */
  async function armAlarms() {
    const permission = "Notification" in window
      ? await Notification.requestPermission()
      : "denied";
    audioContext.current ??= new AudioContext();
    if (audioContext.current.state === "suspended") await audioContext.current.resume();
    setArmed(true);
    setError(permission === "granted" ? "" : "Browser notifications are unavailable; on-screen and audio alarms remain active.");
    delivered.current.clear();
  }

  /**
   * Complete one medication occurrence and stop its reminders.
   * @param reminder - Occurrence being marked taken.
   * @returns No value.
   */
  async function takeMedication(reminder: MedicationReminder) {
    const response = await fetch(`/api/medications/${reminder.medicationId}/doses`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ occurrenceId: reminder.id }),
    });
    if (!response.ok) {
      setError((await response.json()).error);
      return;
    }
    setError("");
    setReminders((current) => current.filter((item) => item.id !== reminder.id));
  }

  /**
   * Postpone an unanswered occurrence.
   * @param reminder - Occurrence to snooze.
   * @returns No value.
   */
  async function snoozeMedication(reminder: MedicationReminder) {
    const response = await fetch(`/api/medications/occurrences/${reminder.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ snoozeMinutes: 10 }),
    });
    if (!response.ok) {
      setError((await response.json()).error);
      return;
    }
    setError("");
    setReminders((current) => current.filter((item) => item.id !== reminder.id));
  }

  /**
   * Disable the schedule behind one reminder while retaining dose history.
   * @param reminder - Occurrence whose schedule should stop.
   * @returns No value.
   */
  async function disableSchedule(reminder: MedicationReminder) {
    const response = await fetch(`/api/medications/schedules/${reminder.scheduleId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled: false }),
    });
    if (!response.ok) {
      setError((await response.json()).error);
      return;
    }
    setError("");
    setReminders((current) => current.filter((item) => item.scheduleId !== reminder.scheduleId));
  }

  const reminder = reminders[0];
  return (
    <>
      {error && !reminder && <p className="profile-note" role="alert">{error}</p>}
      {!armed && (
        <button className="medication-arm" type="button" onClick={armAlarms}>
          <BellRing aria-hidden="true" size={18} /> Arm medication alarms
        </button>
      )}
      {reminder && (
        <section
          className={`medication-alarm severity-${reminder.severity}`}
          role="alertdialog"
          aria-modal="true"
          aria-labelledby="medication-alarm-title"
        >
          <ShieldAlert aria-hidden="true" size={42} />
          <h2 id="medication-alarm-title">
            Take {reminder.medication.displayName}
          </h2>
          <p>{reminder.medication.dosageText}</p>
          {error && <p role="alert">{error}</p>}
          <p>
            {reminder.severity === 3
              ? "Critical: this dose is still unanswered after one hour."
              : `Reminder level ${reminder.severity}.`}
          </p>
          <div className="medication-alarm-actions">
            <button type="button" onClick={() => takeMedication(reminder)}>
              <Pill aria-hidden="true" size={18} /> Taken
            </button>
            <button type="button" onClick={() => snoozeMedication(reminder)}>Snooze 10 min</button>
            <button type="button" onClick={() => disableSchedule(reminder)}>Disable this alarm</button>
          </div>
        </section>
      )}
    </>
  );
}
