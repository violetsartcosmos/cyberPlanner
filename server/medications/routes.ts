import { Hono } from "hono";
import type { MedicationScheduleFrequency } from "../../shared/planner/medications";
import { noStore, reportServerError, requireSignIn } from "../http";
import { getDatabase } from "../db/client";
import {
  getDueMedicationReminders,
  materializeMedicationOccurrences,
  mirrorMedicationSchedule,
  recordMedicationDelivery,
  recordMedicationDose,
  saveMedicationSchedule,
  snoozeMedicationOccurrence,
  type MedicationScheduleInput,
} from "./service";

export const medicationRoutes = new Hono();

medicationRoutes.get("", noStore, requireSignIn, async (context) => {
  try {
    return context.json(await getDatabase().medication.findMany({
      include: { refill: true, schedules: true },
      orderBy: [{ critical: "desc" }, { displayName: "asc" }],
    }));
  } catch (error) {
    return reportServerError(context, error, "Could not load medications.");
  }
});

medicationRoutes.patch("/:id", noStore, requireSignIn, async (context) => {
  const body = await context.req.json<{
    reviewed?: boolean;
    displayName?: string;
    medicalName?: string;
    dosageText?: string;
    instructions?: string;
    critical?: boolean;
    active?: boolean;
  }>();
  try {
    return context.json(await getDatabase().medication.update({
      where: { id: context.req.param("id") },
      data: {
        ...(body.reviewed === true ? { reviewRequired: false } : {}),
        ...(body.displayName !== undefined ? { displayName: body.displayName } : {}),
        ...(body.medicalName !== undefined ? { medicalName: body.medicalName } : {}),
        ...(body.dosageText !== undefined ? { dosageText: body.dosageText } : {}),
        ...(body.instructions !== undefined ? { instructions: body.instructions } : {}),
        ...(body.critical !== undefined ? { critical: body.critical } : {}),
        ...(body.active !== undefined ? { active: body.active } : {}),
      },
    }));
  } catch (error) {
    return reportServerError(context, error, "Could not update medication.");
  }
});

medicationRoutes.delete("/:id", noStore, requireSignIn, async (context) => {
  try {
    await getDatabase().medication.update({
      where: { id: context.req.param("id") },
      data: { active: false },
    });
    return context.body(null, 204);
  } catch (error) {
    return reportServerError(context, error, "Could not remove medication.");
  }
});

medicationRoutes.post("/schedules", noStore, requireSignIn, async (context) => {
  const input = await context.req.json<MedicationScheduleInput>();
  try {
    return context.json(await saveMedicationSchedule(input), 201);
  } catch (error) {
    if (error instanceof Error && (
      error.message === "That medication no longer exists."
      || error.message === "Review this medication before enabling its alarm."
      || error.message === "Choose an end date or select repeat indefinitely."
      || error.message === "The end date must be on or after the start date."
      || error.message === "Medication event duration must be a positive whole number of minutes."
    )) {
      return context.json({ error: error.message }, 400);
    }
    return reportServerError(context, error, "Could not create medication alarm.");
  }
});

medicationRoutes.patch("/schedules/:id", noStore, requireSignIn, async (context) => {
  const body = await context.req.json<{
    name?: string;
    frequency?: MedicationScheduleFrequency;
    intervalMinutes?: number | null;
    repeatDays?: number[];
    localTime?: string;
    timeZone?: string;
    severity?: number;
    recheckMinutes?: number;
    sound?: string;
    enabled?: boolean;
  }>();
  try {
    return context.json(await getDatabase().medicationSchedule.update({
      where: { id: context.req.param("id") },
      data: {
        ...(body.name !== undefined ? { name: body.name } : {}),
        ...(body.frequency !== undefined ? { frequency: body.frequency } : {}),
        ...(body.intervalMinutes !== undefined ? { intervalMinutes: body.intervalMinutes } : {}),
        ...(body.repeatDays !== undefined ? { repeatDays: body.repeatDays } : {}),
        ...(body.localTime !== undefined ? { localTime: body.localTime } : {}),
        ...(body.timeZone !== undefined ? { timeZone: body.timeZone } : {}),
        ...(body.severity !== undefined ? { severity: body.severity } : {}),
        ...(body.recheckMinutes !== undefined ? { recheckMinutes: body.recheckMinutes } : {}),
        ...(body.sound !== undefined ? { sound: body.sound } : {}),
        ...(body.enabled !== undefined ? { enabled: body.enabled } : {}),
      },
    }));
  } catch (error) {
    return reportServerError(context, error, "Could not update medication alarm.");
  }
});

medicationRoutes.delete("/schedules/:id", noStore, requireSignIn, async (context) => {
  try {
    await getDatabase().medicationSchedule.update({
      where: { id: context.req.param("id") },
      data: { enabled: false },
    });
    return context.body(null, 204);
  } catch (error) {
    return reportServerError(context, error, "Could not remove medication alarm.");
  }
});

medicationRoutes.post("/schedules/:id/google", noStore, requireSignIn, async (context) => {
  try {
    const eventId = await mirrorMedicationSchedule(context.req.param("id"));
    return context.json({ eventId, message: "Google Calendar medication reminders created." }, 201);
  } catch (error) {
    return reportServerError(context, error, "Could not create Google medication reminders.");
  }
});

medicationRoutes.get("/reminders", noStore, requireSignIn, async (context) => {
  try {
    const now = new Date();
    await materializeMedicationOccurrences(
      new Date(now.getTime() - 24 * 60 * 60_000),
      new Date(now.getTime() + 48 * 60 * 60_000),
    );
    return context.json(await getDueMedicationReminders(now, false));
  } catch (error) {
    return reportServerError(context, error, "Could not load medication reminders.");
  }
});

medicationRoutes.post("/:id/doses", noStore, requireSignIn, async (context) => {
  const body = await context.req.json<{ occurrenceId?: string; quantity?: number }>();
  try {
    return context.json(await recordMedicationDose(
      context.req.param("id"),
      body.occurrenceId ?? null,
      body.quantity ?? null,
    ), 201);
  } catch (error) {
    if (error instanceof Error && error.message === "That medication dose is already recorded.") {
      return context.json({ error: error.message }, 409);
    }
    if (error instanceof Error && (
      error.message === "That medication no longer exists."
      || error.message === "That medication reminder no longer exists."
    )) {
      return context.json({ error: error.message }, 404);
    }
    return reportServerError(context, error, "Could not record medication dose.");
  }
});

medicationRoutes.patch("/occurrences/:id", noStore, requireSignIn, async (context) => {
  const body = await context.req.json<{ snoozeMinutes: number }>();
  try {
    return context.json(await snoozeMedicationOccurrence(
      context.req.param("id"),
      body.snoozeMinutes,
    ));
  } catch (error) {
    if (error instanceof Error && error.message === "That medication reminder is no longer active.") {
      return context.json({ error: error.message }, 409);
    }
    return reportServerError(context, error, "Could not snooze medication reminder.");
  }
});

medicationRoutes.post(
  "/occurrences/:id/deliveries",
  noStore,
  requireSignIn,
  async (context) => {
    const body = await context.req.json<{ channel: "browser" | "email" | "calendar"; severity: number }>();
    try {
      return context.json(await recordMedicationDelivery(
        context.req.param("id"), body.channel, body.severity,
      ), 201);
    } catch (error) {
      return reportServerError(context, error, "Could not record medication reminder delivery.");
    }
  },
);
