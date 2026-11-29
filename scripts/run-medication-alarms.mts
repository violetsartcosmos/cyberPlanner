import "dotenv/config";
import {
  advanceMedicationOccurrence,
  getDueMedicationReminders,
  materializeMedicationOccurrences,
  recordMedicationDelivery,
} from "../server/medications/service";
import { sendMedicationEmail } from "../server/google/service";
import { getDatabase } from "../server/db/client";

const pollMilliseconds = 30_000;

/**
 * Deliver one due-medication escalation without duplicating normal emails.
 * @param reminder - Persisted due reminder with medication details.
 */
async function sendCriticalEmail(reminder: Awaited<ReturnType<typeof getDueMedicationReminders>>[number]) {
  if (reminder.severity !== 3) return;
  const existing = await getDatabase().medicationDelivery.findUnique({
    where: {
      occurrenceId_channel_severity: {
        occurrenceId: reminder.id,
        channel: "email",
        severity: 3,
      },
    },
  });
  if (existing) return;
  const externalId = await sendMedicationEmail(
    `CRITICAL: Take ${reminder.medication.displayName}`,
    [
      `Medication: ${reminder.medication.displayName}`,
      `Dose: ${reminder.medication.dosageText}`,
      `Scheduled: ${reminder.scheduledAt.toISOString()}`,
      "This medication reminder is still unanswered after one hour.",
      "Open CyberPlanner and mark Taken, snooze, or disable the schedule.",
    ].join("\n"),
  );
  await recordMedicationDelivery(reminder.id, "email", 3);
  await getDatabase().medicationDelivery.update({
    where: {
      occurrenceId_channel_severity: {
        occurrenceId: reminder.id,
        channel: "email",
        severity: 3,
      },
    },
    data: { externalId },
  });
}

/** Run the local medication reminder worker until the process is stopped. */
async function runMedicationAlarmWorker() {
  const now = new Date();
  await materializeMedicationOccurrences(
    new Date(now.getTime() - 24 * 60 * 60_000),
    new Date(now.getTime() + 48 * 60 * 60_000),
  );
  const reminders = await getDueMedicationReminders(now);
  for (const reminder of reminders) {
    await sendCriticalEmail(reminder);
    await advanceMedicationOccurrence(
      reminder.id,
      reminder.severity,
      reminder.schedule.recheckMinutes,
    );
  }
  console.log(`Checked medication reminders: ${reminders.length} due.`);
}

await runMedicationAlarmWorker();
setInterval(() => {
  runMedicationAlarmWorker().catch((error) => console.error("Medication alarm worker failed.", error));
}, pollMilliseconds);
