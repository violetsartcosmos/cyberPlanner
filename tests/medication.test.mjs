import assert from "node:assert/strict";
import test from "node:test";
import { medicationRecurrenceRule } from "../server/medications/calendar.ts";
import { medicationSeverity, medicationTimes } from "../server/medications/service.ts";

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

test("weekly schedules use Monday-through-Sunday indexes", () => {
  const times = medicationTimes(
    schedule({ frequency: "weekly", repeatDays: [0, 2] }),
    new Date("2026-11-23T00:00:00.000Z"),
    new Date("2026-11-29T23:59:59.999Z"),
  );

  assert.equal(times.length, 2);
  assert.deepEqual(times.map((time) => time.toISOString().slice(0, 10)), [
    "2026-11-23", "2026-11-25",
  ]);
});

test("medication recurrence uses the shared weekday codes", () => {
  assert.equal(medicationRecurrenceRule({
    frequency: "weekly",
    intervalMinutes: null,
    repeatDays: [0, 2, 6],
    endDate: new Date("2026-12-31T00:00:00.000Z"),
  }), "RRULE:FREQ=WEEKLY;BYDAY=MO,WE,SU;UNTIL=20261231T235959Z");
});

test("interval recurrence requires interval minutes", () => {
  assert.throws(() => medicationRecurrenceRule({
    frequency: "interval",
    intervalMinutes: null,
    repeatDays: [],
    endDate: null,
  }), /Interval schedules require interval minutes/);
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

test("unanswered medication reminders escalate to persistent critical severity", () => {
  const scheduledAt = new Date("2026-11-29T12:00:00.000Z");

  assert.equal(medicationSeverity(1, 15, scheduledAt, new Date("2026-11-29T12:14:00.000Z")), 1);
  assert.equal(medicationSeverity(1, 15, scheduledAt, new Date("2026-11-29T12:15:00.000Z")), 2);
  assert.equal(medicationSeverity(1, 15, scheduledAt, new Date("2026-11-29T13:00:00.000Z")), 3);
});
