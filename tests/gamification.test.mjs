import assert from "node:assert/strict";
import test from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createMemoryRouter, RouterProvider } from "react-router";
import {
  advancePointAchievements,
  advanceStreakAchievements,
} from "../server/gamification/progress.ts";
import { Achievements } from "../src/features/planner/components/achievements.tsx";
import { QuestLog } from "../src/features/planner/components/quest-log.tsx";
import { plannerCalendarLoader } from "../src/features/planner/services/planner-calendar-route.ts";
import { sessionLoader } from "../src/features/planner/services/session-route.ts";
import { questLogLoader } from "../src/features/planner/services/quest-log-route.ts";
import { profileLoader } from "../src/features/planner/services/profile-route.ts";
import { questBoardLoader } from "../src/features/planner/services/quest-actions.ts";
import { rewardsLoader } from "../src/features/planner/services/gamification-actions.ts";
import { NotificationProvider } from "../src/components/notifications.tsx";

function fixture(achievements, completions = [], points = 0) {
  const client = {
    achievement: {
      findMany: async ({ where }) => achievements.filter((achievement) =>
        !achievement.deleted
        && achievement.tracking === where.tracking
        && (where.taskId === undefined || achievement.taskId === where.taskId)
        && (where.earnedAt !== null || achievement.earnedAt === where.earnedAt)
      ),
      update: async ({ where, data }) => Object.assign(achievements.find((item) => item.id === where.id), data),
    },
    routineTaskCompletion: { findMany: async () => completions },
    pointLedger: { aggregate: async () => ({ _sum: { amount: state.points } }) },
  };
  const state = { points };
  return { client, state };
}

test("the session loader preserves the selected date without task-read flags", async (t) => {
  let url;
  t.mock.method(globalThis, "fetch", async (input) => {
    url = input;
    return Response.json({ authenticated: false, missingConfiguration: [], authError: "" });
  });
  await sessionLoader({ request: new Request("http://localhost/profile?date=2026-11-21") });
  assert.equal(url, "/api/session?date=2026-11-21");
});

test("the session loader accepts the reduced app-shell response", async (t) => {
  const page = {
    authenticated: true, email: "planner@example.test", today: "2026-11-21",
    selected: "2026-11-21", balance: 12,
    totalXp: 0,
  };
  t.mock.method(globalThis, "fetch", async () => Response.json(page));
  assert.deepEqual(await sessionLoader({ request: new Request("http://localhost/physical-therapy") }), page);
});

test("the session loader forwards cancellation and reports API errors", async (t) => {
  let fetchOptions;
  t.mock.method(globalThis, "fetch", async (_input, options) => {
    fetchOptions = options;
    return new Response(null, { status: 503 });
  });
  const request = new Request("http://localhost/profile?date=2026-11-21");
  await assert.rejects(sessionLoader({ request }), /Could not load the session \(503\)/);
  assert.equal(fetchOptions.signal, request.signal);
});

test("the quest-board loader reads only quests", async (t) => {
  let requestedUrl;
  t.mock.method(globalThis, "fetch", async (input) => {
    requestedUrl = input;
    return Response.json([{ id: "quest-1", title: "Learn", kind: "main", tier: "Rare", points: 50, description: "", completedAt: null }]);
  });
  const quests = await questBoardLoader({ request: new Request("http://localhost/quest-board?date=2026-11-21") });
  assert.equal(requestedUrl, "/api/quests");
  assert.equal(quests[0].id, "quest-1");
});

test("the rewards loader reads selected-date points, balance and redemption history", async (t) => {
  const requestedUrls = [];
  t.mock.method(globalThis, "fetch", async (input) => {
    requestedUrls.push(input);
    return Response.json(input.includes("/api/rewards")
      ? [{ id: "snacks", title: "Snacks", cost: 50 }]
      : {
        balance: 90,
        redemptions: [{ rewardId: "snacks", rewardName: "Snacks", amount: 10, createdAt: "2026-11-21T12:00:00.000Z" }],
        todayPoints: 20,
        earnedTaskKeys: [],
      });
  });
  const result = await rewardsLoader({ request: new Request("http://localhost/rewards?date=2026-11-21") });
  assert.deepEqual(requestedUrls.sort(), [
    "/api/points?date=2026-11-21",
    "/api/rewards",
  ]);
  assert.equal(result.balance, 90);
  assert.deepEqual(result.rewards, [{ id: "snacks", title: "Snacks", cost: 50 }]);
  assert.equal(result.redemptions.length, 1);
});

test("the dashboard and calendar loader requests one selected-date page summary", async (t) => {
  const requestedUrls = [];
  const request = new Request("http://localhost/calendar?date=2026-11-21");
  t.mock.method(globalThis, "fetch", async (input, options) => {
    requestedUrls.push({ input, signal: options.signal });
    return Response.json({
      checks: { "2026-11-21": ["1"] }, routines: [], routineGroups: [],
      achievements: [], totalXp: 125, tasks: [],
      earnedTaskKeys: [], todayPoints: 20,
    });
  });
  const result = await plannerCalendarLoader({ request });
  assert.equal(result.todayPoints, 20);
  assert.deepEqual(requestedUrls, [{
    input: "/api/planner/calendar?date=2026-11-21",
    signal: request.signal,
  }]);
});

test("the dashboard and calendar loader treats an unauthenticated read as unavailable", async (t) => {
  t.mock.method(globalThis, "fetch", async () => new Response(null, { status: 401 }));
  assert.equal(
    await plannerCalendarLoader({ request: new Request("http://localhost/?date=2026-11-21") }),
    null,
  );
});

test("the dashboard and calendar loader propagates API errors", async (t) => {
  t.mock.method(globalThis, "fetch", async () => Response.json({ error: "Could not load calendar data." }, { status: 500 }));
  await assert.rejects(
    plannerCalendarLoader({ request: new Request("http://localhost/calendar?date=2026-11-21") }),
    /Could not load calendar data/,
  );
});

test("the quest-log loader reads routines, templates, and acceptance history", async (t) => {
  const requestedUrls = [];
  t.mock.method(globalThis, "fetch", async (input) => {
    requestedUrls.push(input);
    if (input === "/api/routines") {
      return Response.json({ routines: [], routineGroups: [] });
    }
    if (input === "/api/quest-templates") {
      return Response.json([]);
    }
    return Response.json({ templateIds: ["accepted-template"] });
  });
  assert.deepEqual(
    await questLogLoader({ request: new Request("http://localhost/quest-log?date=2026-11-23") }),
    { routines: [], routineGroups: [], templates: [], acceptedTemplateIds: ["accepted-template"] },
  );
  assert.deepEqual(requestedUrls.sort(), [
    "/api/quest-templates",
    "/api/quest-templates/accepted",
    "/api/routines",
  ]);
});

test("the profile loader reads only profile-owned resources", async (t) => {
  let requestedUrl;
  t.mock.method(globalThis, "fetch", async (input) => {
    requestedUrl = input;
    return Response.json({
      checks: {}, routines: [], routineGroups: [], achievements: [],
      totalXp: 125,
    });
  });
  assert.deepEqual(
    await profileLoader({ request: new Request("http://localhost/profile?date=2026-11-23") }),
    { checks: {}, routines: [], routineGroups: [], achievements: [], totalXp: 125 },
  );
  assert.equal(requestedUrl, "/api/profile");
});

test("page-owned loaders propagate errors and cancellation without unrelated requests", async (t) => {
  const fetch = t.mock.method(globalThis, "fetch");
  const cases = [
    [questBoardLoader, "/quest-board?date=2026-11-21", "/api/quests", "Could not load quests"],
    [questLogLoader, "/quest-log?date=2026-11-21", "/api/routines", "Could not load routines"],
    [rewardsLoader, "/rewards?date=2026-11-21", "/api/points?date=2026-11-21", "Could not load rewards"],
    [profileLoader, "/profile?date=2026-11-21", "/api/profile", "Could not load profile"],
  ];
  for (const [loader, pageUrl, resourceUrl, message] of cases) {
    const request = new Request(`http://localhost${pageUrl}`);
    fetch.mock.mockImplementation(async (url, options) => {
      assert.equal(options.signal, request.signal);
      if (url === resourceUrl) return new Response(null, { status: 503 });
      return Response.json(url.includes("/api/routines")
        ? { routines: [], routineGroups: [] }
        : url.includes("/accepted") ? { templateIds: [] } : []);
    });
    await assert.rejects(loader({ request, params: {} }), new RegExp(message));
    fetch.mock.mockImplementation(async () => { throw new DOMException("Aborted", "AbortError"); });
    await assert.rejects(loader({ request, params: {} }), { name: "AbortError" });
  }
});

test("points achievements increment from newly inserted awards and award XP once", async () => {
  const achievement = {
    id: "points", title: "Points", tracking: "points", target: 100,
    current: 90, xp: 25, icon: "award", earnedAt: null, awardedXp: 0, deleted: false,
  };
  const { client } = fixture([achievement]);
  assert.deepEqual(await advancePointAchievements(client, 10), [
    { id: "points", title: "Points", icon: "award", xp: 25 },
  ]);
  assert.equal(achievement.awardedXp, 25);
  assert.equal(achievement.current, 100);
  assert.ok(achievement.earnedAt instanceof Date);
  assert.deepEqual(await advancePointAchievements(client, 50), []);
  assert.equal(achievement.awardedXp, 25);
});

test("streak achievements increment by day and subtract the latest uncheck", async () => {
  const achievement = {
    id: "water", title: "Water", tracking: "streak", taskId: "3",
    milestoneInterval: 3, target: 3, current: 0, bestStreak: 0,
    lastCompletedDay: null, xp: 50, icon: "droplet", earnedAt: null, awardedXp: 0, deleted: false,
  };
  const { client } = fixture([achievement]);
  assert.deepEqual(await advanceStreakAchievements(client, "2026-11-15", true, "3"), []);
  assert.deepEqual(await advanceStreakAchievements(client, "2026-11-16", true, "3"), []);
  assert.deepEqual(await advanceStreakAchievements(client, "2026-11-17", true, "3"), [
    { id: "water", title: "Water", icon: "droplet", xp: 50 },
  ]);
  assert.equal(achievement.current, 3);
  assert.equal(achievement.bestStreak, 3);
  assert.equal(achievement.target, 6);
  assert.equal(achievement.awardedXp, 50);
  const earnedAt = achievement.earnedAt;
  assert.deepEqual(await advanceStreakAchievements(client, "2026-11-18", true, "3"), []);
  assert.deepEqual(await advanceStreakAchievements(client, "2026-11-18", false, "3"), []);
  assert.equal(achievement.current, 3);
  assert.equal(achievement.bestStreak, 4);
  assert.equal(achievement.target, 6);
  assert.equal(achievement.awardedXp, 50);
  assert.equal(achievement.earnedAt, earnedAt);
});

test("activity streak increments once when a day becomes active", async () => {
  const achievement = {
    id: "active", title: "Active", tracking: "activity_streak", taskId: null,
    milestoneInterval: 2, target: 2, current: 0, bestStreak: 0,
    lastCompletedDay: null, xp: 10, icon: "flame", earnedAt: null, awardedXp: 0, deleted: false,
  };
  const { client } = fixture([achievement]);
  assert.deepEqual(await advanceStreakAchievements(client, "2026-11-20", true, null), []);
  assert.equal(achievement.current, 1);
  assert.deepEqual(await advanceStreakAchievements(client, "2026-11-21", true, null), [
    { id: "active", title: "Active", icon: "flame", xp: 10 },
  ]);
  assert.equal(achievement.target, 4);
  assert.equal(achievement.awardedXp, 10);
});

test("achievement cards show earned and in-progress status without manual controls", () => {
  const base = { description: "Earn points", category: "Daily & Routine", tier: "Common", xp: 25, target: 100, current: 50, icon: "award", tracking: "points", taskId: null, milestoneInterval: null, reward: "", awardedXp: 0 };
  const achievements = [
    { ...base, id: "earned", title: "Earned goal", earnedAt: "2026-11-20T00:00:00Z", awardedXp: 25 },
    { ...base, id: "progress", title: "Upcoming goal", earnedAt: null },
  ];
  const router = createMemoryRouter([{ path: "/", element: React.createElement(Achievements, { achievements, earned: 1 }) }]);
  const html = renderToStaticMarkup(React.createElement(NotificationProvider, null, React.createElement(RouterProvider, { router })));
  assert.match(html, /1 \/ 2 earned/);
  assert.match(html, /> EARNED · COMMON/);
  assert.match(html, /IN PROGRESS/);
  assert.match(html, /<option value="progress">In progress<\/option>/);
  assert.doesNotMatch(html, /\b(?:locked|unlocked|badges)\b/i);
  assert.doesNotMatch(html, /name="intent" value="(?:advance|delete)_achievement"/);
});

test("the achievements page displays its empty-filter message when there are no cards", () => {
  const router = createMemoryRouter([{ path: "/", element: React.createElement(Achievements, { achievements: [], earned: 0 }) }]);
  const html = renderToStaticMarkup(React.createElement(NotificationProvider, null, React.createElement(RouterProvider, { router })));
  assert.match(html, /No achievements match these filters/);
});

test("quest log shows unaccepted templates in their seeded tracks", () => {
  const templates = [
    { id: "one", track: "cyber", kind: "boss", title: "Cyber boss", points: 150 },
    { id: "two", track: "life", kind: "main", title: "Life quest", points: 50 },
    { id: "three", track: "life", kind: "boss", title: "Already accepted", points: 150 },
  ];
  const router = createMemoryRouter([{ path: "/", element: React.createElement(QuestLog, {
    routines: [], routineGroups: [], templates, acceptedTemplateIds: ["three"], selected: "2026-11-23",
  }) }]);
  const html = renderToStaticMarkup(React.createElement(NotificationProvider, null, React.createElement(RouterProvider, { router })));
  assert.match(html, /Cyber boss/);
  assert.match(html, /Life quest/);
  assert.doesNotMatch(html, /Already accepted/);
});

test("quest log routine forms target their resource URL, not template acceptance", () => {
  const router = createMemoryRouter([{
    path: "/",
    children: [{
      path: "quest-log",
      element: React.createElement(QuestLog, {
        routines: [{ id: "3", list: "morning", title: "Water", kind: "side", points: 10 }],
        routineGroups: [],
        templates: [{ id: "one", track: "cyber", kind: "boss", title: "Cyber boss", points: 150 }],
        acceptedTemplateIds: [],
        selected: "2026-11-23",
      }),
    }],
  }], { initialEntries: ["/quest-log?date=2026-11-23"] });
  const html = renderToStaticMarkup(React.createElement(NotificationProvider, null, React.createElement(RouterProvider, { router })));
  assert.match(html, /<form[^>]*action="\/routines\/3"/);
  assert.doesNotMatch(html, /name="intent"|name="taskId"/);
  assert.match(html, /<form[^>]*action="\/quest-log\/templates\/one\/accept"/);
  assert.doesNotMatch(html, /name="intent" value="accept_template"|name="templateId"/);
});
