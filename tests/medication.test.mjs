import assert from "node:assert/strict";
import test from "node:test";
import { medicationRecurrenceRule } from "../server/medications/calendar.ts";
import { medicationSeverity, medicationTimes } from "../server/medications/service.ts";
import { createMedicationScheduleAction } from "../src/features/medications/services/medication-route.ts";

function schedule(overrides = {}) {
  return {
    id: "schedule",
    medicationId: "medication",
    name: "Morning dose",
    frequency: "daily",
    intervalMinutes: null,
    repeatDays: [],
    localTime: "06:00",
    timeZone: "America/Chicago",
    startDate: new Date("2026-01-01T00:00:00.000Z"),
    endDate: null,
    durationMinutes: 10,
    severity: 1,
    recheckMinutes: 15,
    sound: "default",
    enabled: true,
    googleEventId: null,
    createdAt: new Date(),
    updatedAt: new Date(),
    medication: { active: true, reviewRequired: false },
    ...overrides,
  };
}

test("medication schedules remain in local time across daylight saving dates", () => {
  const winter = medicationTimes(
    schedule(),
    new Date("2026-01-12T00:00:00.000Z"),
    new Date("2026-01-12T23:59:59.999Z"),
  );
  const summer = medicationTimes(
    schedule(),
    new Date("2026-07-12T00:00:00.000Z"),
    new Date("2026-07-12T23:59:59.999Z"),
  );

  assert.equal(winter[0].toISOString(), "2026-01-12T12:00:00.000Z");
  assert.equal(summer[0].toISOString(), "2026-07-12T11:00:00.000Z");
});

test("medication schedules handle missing and repeated daylight saving times", () => {
  const missingTime = medicationTimes(
    schedule({ localTime: "02:30" }),
    new Date("2026-03-08T00:00:00.000Z"),
    new Date("2026-03-09T00:00:00.000Z"),
  );
  const repeatedTime = medicationTimes(
    schedule({ localTime: "01:30" }),
    new Date("2026-11-01T00:00:00.000Z"),
    new Date("2026-11-02T00:00:00.000Z"),
  );

  assert.equal(missingTime[0].toISOString(), "2026-03-08T08:30:00.000Z");
  assert.equal(repeatedTime[0].toISOString(), "2026-11-01T06:30:00.000Z");
});

test("weekly schedules use Monday-through-Sunday indexes", () => {
  const times = medicationTimes(
    schedule({ frequency: "weekly", repeatDays: [0, 2, 6] }),
    new Date("2026-11-23T00:00:00.000Z"),
    new Date("2026-11-29T23:59:59.999Z"),
  );

  assert.equal(times.length, 3);
  assert.deepEqual(times.map((time) => time.toISOString().slice(0, 10)), [
    "2026-11-23", "2026-11-25", "2026-11-29",
  ]);
});

test("daily schedules include their start and end dates in the schedule time zone", () => {
  const times = medicationTimes(
    schedule({
      startDate: new Date("2026-01-02T00:00:00.000Z"),
      endDate: new Date("2026-01-03T00:00:00.000Z"),
    }),
    new Date("2026-01-01T00:00:00.000Z"),
    new Date("2026-01-05T00:00:00.000Z"),
  );

  assert.deepEqual(times.map((time) => time.toISOString()), [
    "2026-01-02T12:00:00.000Z", "2026-01-03T12:00:00.000Z",
  ]);
});

test("interval schedules stay anchored to elapsed time and include window boundaries", () => {
  const intervalSchedule = schedule({
    frequency: "interval",
    intervalMinutes: 60,
    localTime: "01:30",
    startDate: new Date("2026-03-08T00:00:00.000Z"),
  });
  const times = medicationTimes(
    intervalSchedule,
    new Date("2026-03-08T08:30:00.000Z"),
    new Date("2026-03-08T09:30:00.000Z"),
  );
  const beforeStart = medicationTimes(
    intervalSchedule,
    new Date("2026-03-08T06:00:00.000Z"),
    new Date("2026-03-08T07:30:00.000Z"),
  );
  const afterBoundary = medicationTimes(
    intervalSchedule,
    new Date("2026-03-08T08:30:00.001Z"),
    new Date("2026-03-08T09:30:00.000Z"),
  );

  assert.deepEqual(times.map((time) => time.toISOString()), [
    "2026-03-08T08:30:00.000Z", "2026-03-08T09:30:00.000Z",
  ]);
  assert.deepEqual(beforeStart.map((time) => time.toISOString()), ["2026-03-08T07:30:00.000Z"]);
  assert.deepEqual(afterBoundary.map((time) => time.toISOString()), ["2026-03-08T09:30:00.000Z"]);
});

test("medication recurrence uses the shared weekday codes", () => {
  assert.equal(medicationRecurrenceRule({
    frequency: "weekly",
    intervalMinutes: null,
    repeatDays: [0, 2, 6],
    endDate: new Date("2026-12-31T00:00:00.000Z"),
  }), "RRULE:FREQ=WEEKLY;BYDAY=MO,WE,SU;UNTIL=20261231T235959Z");
});

test("medication schedule creation forwards the required end date and duration", async (t) => {
  let submittedBody;
  t.mock.method(globalThis, "fetch", async (requestUrl, requestOptions) => {
    assert.equal(requestUrl, "/api/medications/schedules");
    submittedBody = JSON.parse(requestOptions.body);
    return Response.json({ id: "schedule-id" }, { status: 201 });
  });
  const scheduleRequest = new Request("http://localhost/medications/schedules", {
    method: "POST",
    body: new URLSearchParams({
      medicationId: "medication-id",
      name: "Morning dose",
      frequency: "daily",
      localTime: "06:00",
      startDate: "2026-12-05",
      endDate: "2026-12-31",
      durationMinutes: "25",
      recheckMinutes: "15",
    }),
  });

  const result = await createMedicationScheduleAction({ request: scheduleRequest });

  assert.equal(submittedBody.endDate, "2026-12-31");
  assert.equal(submittedBody.durationMinutes, 25);
  assert.equal(result.status, 201);
});

test("medication schedule creation rejects a missing end date before calling the API", async (t) => {
  let requestSent = false;
  t.mock.method(globalThis, "fetch", async () => {
    requestSent = true;
    return Response.json({ id: "schedule-id" }, { status: 201 });
  });
  const scheduleRequest = new Request("http://localhost/medications/schedules", {
    method: "POST",
    body: new URLSearchParams({
      medicationId: "medication-id",
      name: "Morning dose",
      frequency: "daily",
      localTime: "06:00",
      startDate: "2026-12-05",
      recheckMinutes: "15",
    }),
  });

  const result = await createMedicationScheduleAction({ request: scheduleRequest });

  assert.equal(result.status, 400);
  assert.equal(requestSent, false);
});

test("medication schedule creation sends null for indefinite recurrence", async (t) => {
  let submittedBody;
  t.mock.method(globalThis, "fetch", async (_requestUrl, requestOptions) => {
    submittedBody = JSON.parse(requestOptions.body);
    return Response.json({ id: "schedule-id" }, { status: 201 });
  });
  const scheduleRequest = new Request("http://localhost/medications/schedules", {
    method: "POST",
    body: new URLSearchParams({
      medicationId: "medication-id",
      name: "Morning dose",
      frequency: "daily",
      localTime: "06:00",
      startDate: "2026-12-05",
      durationMinutes: "25",
      repeatIndefinitely: "true",
      recheckMinutes: "15",
    }),
  });

  const result = await createMedicationScheduleAction({ request: scheduleRequest });

  assert.equal(submittedBody.endDate, null);
  assert.equal(result.status, 201);
});

test("interval recurrence requires interval minutes", () => {
  assert.throws(() => medicationRecurrenceRule({
    frequency: "interval",
    intervalMinutes: null,
    repeatDays: [],
    endDate: null,
  }), /Interval schedules require interval minutes/);
});

test("null end date creates an unbounded recurrence rule", () => {
  assert.equal(medicationRecurrenceRule({
    frequency: "daily",
    intervalMinutes: null,
    repeatDays: [],
    endDate: null,
  }), "RRULE:FREQ=DAILY");
});

test("review-required or disabled schedules create no occurrences", () => {
  assert.deepEqual(medicationTimes(
    schedule({ medication: { active: true, reviewRequired: true } }),
    new Date("2026-11-23T00:00:00.000Z"),
    new Date("2026-11-23T23:59:59.999Z"),
  ), []);
  assert.deepEqual(medicationTimes(
    schedule({ enabled: false }),
    new Date("2026-11-23T00:00:00.000Z"),
    new Date("2026-11-23T23:59:59.999Z"),
  ), []);
});

test("every-other-day schedules follow the start date across local calendar days", () => {
  const times = medicationTimes(
    schedule({
      frequency: "every_other_day",
      startDate: new Date("2026-11-29T00:00:00.000Z"),
    }),
    new Date("2026-11-29T00:00:00.000Z"),
    new Date("2026-12-05T23:59:59.999Z"),
  );

  assert.deepEqual(times.map((time) => time.toISOString().slice(0, 10)), [
    "2026-11-29", "2026-12-01", "2026-12-03", "2026-12-05",
  ]);
});

test("every-other-day schedules count calendar days across a leap day", () => {
  const times = medicationTimes(
    schedule({
      frequency: "every_other_day",
      startDate: new Date("2024-02-28T00:00:00.000Z"),
    }),
    new Date("2024-02-28T00:00:00.000Z"),
    new Date("2024-03-04T23:59:59.999Z"),
  );

  assert.deepEqual(times.map((time) => time.toISOString().slice(0, 10)), [
    "2024-02-28", "2024-03-01", "2024-03-03",
  ]);
});

test("unanswered medication reminders escalate to persistent critical severity", () => {
  const scheduledAt = new Date("2026-11-29T12:00:00.000Z");

  assert.equal(medicationSeverity(1, 15, scheduledAt, new Date("2026-11-29T12:14:00.000Z")), 1);
  assert.equal(medicationSeverity(1, 15, scheduledAt, new Date("2026-11-29T12:15:00.000Z")), 2);
  assert.equal(medicationSeverity(1, 15, scheduledAt, new Date("2026-11-29T13:00:00.000Z")), 3);
  assert.equal(medicationSeverity(3, 15, scheduledAt, new Date("2026-11-29T12:15:00.000Z")), 3);
  assert.equal(medicationSeverity(1, 0, scheduledAt, new Date("2026-11-29T11:59:00.000Z")), 2);
});
