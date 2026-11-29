import "dotenv/config";
import { readFile } from "node:fs/promises";
import { getDatabase } from "../server/db/client";

type MedicationRow = {
  source_key: string;
  review_required: string;
  critical: string;
  display_name: string;
  medical_name: string;
  dosage_text: string;
  label_schedule: string;
  quantity: string;
  refills_remaining: string;
  refill_by: string;
  source_images: string;
  source_notes: string;
};

/** Parse the local medication CSV without sending its contents to another service. */
function parseCsv(content: string): MedicationRow[] {
  const rows: string[][] = [];
  let row: string[] = [];
  let value = "";
  let quoted = false;
  for (const character of content) {
    if (character === "\"") {
      quoted = !quoted;
      continue;
    }
    if (character === "," && !quoted) {
      row.push(value);
      value = "";
      continue;
    }
    if (character === "\n" && !quoted) {
      row.push(value);
      rows.push(row);
      row = [];
      value = "";
      continue;
    }
    if (character !== "\r") value += character;
  }
  if (value || row.length) rows.push([...row, value]);
  const [headers, ...values] = rows;
  return values
    .filter((columns) => columns.some(Boolean))
    .map((columns) => {
      if (columns.length !== headers.length) {
        throw new Error(`Medication CSV row has ${columns.length} fields; expected ${headers.length}.`);
      }
      return Object.fromEntries(
        headers.map((header, columnIndex) => [header, columns[columnIndex]]),
      ) as MedicationRow;
    });
}

/** Upsert photographed medication labels while keeping every schedule disabled. */
async function importMedications() {
  const content = await readFile("docs/meds_data/medications.csv", "utf8");
  const medications = parseCsv(content);
  if (!process.argv.includes("--apply")) {
    console.log(`Reviewed ${medications.length} medication rows. No database changes were made.`);
    console.log("Run `npm run meds:import -- --apply` to import them with alarms disabled.");
    return;
  }

  const database = getDatabase();
  for (const medication of medications) {
    const quantity = Number(medication.quantity);
    const refillsRemaining = medication.refills_remaining === ""
      ? null
      : Number(medication.refills_remaining);
    const refillBy = medication.refill_by
      ? new Date(`${medication.refill_by}T00:00:00.000Z`)
      : null;
    const savedMedication = await database.medication.upsert({
      where: { sourceKey: medication.source_key },
      update: {
        displayName: medication.display_name,
        medicalName: medication.medical_name,
        dosageText: medication.dosage_text,
        instructions: medication.label_schedule,
        sourceNotes: `${medication.source_notes}\nImages: ${medication.source_images}`,
        reviewRequired: medication.review_required === "true",
        critical: medication.critical === "true",
      },
      create: {
        sourceKey: medication.source_key,
        displayName: medication.display_name,
        medicalName: medication.medical_name,
        dosageText: medication.dosage_text,
        instructions: medication.label_schedule,
        sourceNotes: `${medication.source_notes}\nImages: ${medication.source_images}`,
        reviewRequired: medication.review_required === "true",
        critical: medication.critical === "true",
        refill: medication.quantity !== "" && Number.isFinite(quantity)
          ? {
            create: {
              quantityOnHand: quantity,
              refillsRemaining,
              refillBy,
            },
          }
          : undefined,
      },
    });
    const scheduleName = medication.source_key === "estradiol-dose-not-provided"
      ? "Estradiol cream every other day"
      : medication.source_key === "dotti-dose-not-provided"
        ? "Dotti patch Sunday and Wednesday"
        : null;
    if (!scheduleName) continue;
    const existingSchedule = await database.medicationSchedule.findFirst({
      where: { medicationId: savedMedication.id, name: scheduleName },
    });
    if (!existingSchedule) {
      await database.medicationSchedule.create({
        data: {
          medicationId: savedMedication.id,
          name: scheduleName,
          frequency: medication.source_key === "estradiol-dose-not-provided"
            ? "every_other_day"
            : "weekly",
          repeatDays: medication.source_key === "dotti-dose-not-provided" ? [2, 6] : [],
          localTime: "06:00",
          timeZone: "America/Chicago",
          startDate: new Date("2026-11-29T00:00:00.000Z"),
          severity: 3,
          recheckMinutes: 15,
          sound: "critical",
          enabled: false,
        },
      });
    }
  }
  console.log(`Imported ${medications.length} medication records. Alarms remain disabled.`);
}

await importMedications();
