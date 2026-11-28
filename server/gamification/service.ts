import { dateString, getDatabase, serializableTransaction } from "../db/client";
import { awardTaskPoints } from "../points/service";
import { loadRoutines, routineId } from "../routines/definitions";
import { dateKey } from "../../shared/planner/utils";
import { earnedAchievementSummary } from "./progress";

export type AchievementInput = {
  title: string;
  description: string;
  category: string;
  tier: string;
  xp: number;
  target: number;
  tracking: "points" | "streak";
  taskId?: string | null;
  reward?: string;
};

export type QuestInput = {
  title: string;
  description: string;
  kind: string;
  tier: string;
  points: number;
};

export async function getGamification(today: string) {
  void today;
  return serializableTransaction(async (client) => {
    const completions = await client.routineTaskCompletion.findMany({ orderBy: [{ day: "asc" }, { taskId: "asc" }] });
    const [achievements, quests, taskXp, achievementXp, { routines, routineGroups }] = await Promise.all([
      client.achievement.findMany({ where: { deleted: false }, orderBy: { createdAt: "asc" } }),
      client.quest.findMany({ where: { deleted: false }, orderBy: { createdAt: "desc" } }),
      client.pointLedger.aggregate({ where: { entryType: "earn" }, _sum: { amount: true } }),
      client.achievement.aggregate({ _sum: { awardedXp: true } }),
      loadRoutines(client),
    ]);
    return {
      achievements: achievements.map(({ earnedAt, lastCompletedDay, ...achievement }) => ({
        ...achievement,
        earnedAt: earnedAt?.toISOString() ?? null,
        lastCompletedDay: lastCompletedDay?.toISOString() ?? null,
      })),
      quests: quests.map(({ completedAt, ...quest }) => ({
        ...quest,
        completedAt: completedAt?.toISOString() ?? null,
      })),
      totalXp: (taskXp._sum.amount ?? 0) + (achievementXp._sum.awardedXp ?? 0),
      completions,
      routines,
      routineGroups,
    };
  });
}

export async function saveAchievement(id: string | null, input: AchievementInput) {
  if (id) throw new Error("Existing achievements cannot be edited.");
  return serializableTransaction(async (client) => {
    const tracking = input.tracking.trim();
    const taskId = tracking === "streak" ? input.taskId?.trim() ?? null : null;
    if (tracking === "streak") {
      const id = taskId && routineId(taskId);
      if (!id || !(await client.routineTask.findFirst({ where: { id, list: { in: ["morning", "night"] } } }))) {
        throw new Error("Choose a valid routine task.");
      }
    }
    const state = await client.gamificationState.findUnique({
      where: { singleton: true },
    });
    const current = tracking === "points"
      ? Math.min(state?.earnedPoints ?? 0, input.target)
      : 0;
    const earned = tracking === "points" && current >= input.target;
    const achievement = await client.achievement.create({ data: {
      title: input.title.trim(), description: input.description.trim(),
      category: input.category.trim(), tier: input.tier.trim(),
      xp: input.xp, target: input.target, tracking,
      taskId, reward: (input.reward ?? "").trim(),
      milestoneInterval: tracking === "streak" ? input.target : null,
      current,
      earnedAt: earned ? new Date() : null,
      awardedXp: earned ? input.xp : 0,
    } });
    return {
      achievement,
      earnedAchievements: earned ? [earnedAchievementSummary(achievement)] : [],
    };
  });
}

/**
 * Calculates the XP total used by the shared shell from persisted awards.
 * @param today - The date used to refresh date-dependent achievement progress.
 * @returns The XP total; read-only requests never report newly earned milestones.
 */
export async function getSessionHeaderSummary(today: string) {
  void today;
  return serializableTransaction(async (client) => {
    const [taskXp, achievementXp] = await Promise.all([
      client.pointLedger.aggregate({ where: { entryType: "earn" }, _sum: { amount: true } }),
      client.achievement.aggregate({ _sum: { awardedXp: true } }),
    ]);
    return {
      totalXp: (taskXp._sum.amount ?? 0) + (achievementXp._sum.awardedXp ?? 0),
    };
  });
}

/**
 * Builds the profile's persisted completion history, achievement progress, and XP total.
 * @param today - The date used to refresh date-dependent achievement progress.
 * @returns The profile resources without quests or selected-date task state.
 */
export async function getProfileSummary(today: string) {
  void today;
  return serializableTransaction(async (client) => {
    const completions = await client.routineTaskCompletion.findMany({
      orderBy: [{ day: "asc" }, { taskId: "asc" }],
    });
    const [achievements, taskXp, achievementXp, { routines, routineGroups }] = await Promise.all([
      client.achievement.findMany({ where: { deleted: false }, orderBy: { createdAt: "asc" } }),
      client.pointLedger.aggregate({ where: { entryType: "earn" }, _sum: { amount: true } }),
      client.achievement.aggregate({ _sum: { awardedXp: true } }),
      loadRoutines(client),
    ]);
    const checks: Record<string, string[]> = {};
    for (const completion of completions) {
      const date = dateString(completion.day);
      (checks[date] ??= []).push(String(completion.taskId));
    }
    return {
      checks,
      routines,
      routineGroups,
      achievements: achievements.map(({ earnedAt, lastCompletedDay, ...achievement }) => ({
        ...achievement,
        earnedAt: earnedAt?.toISOString() ?? null,
        lastCompletedDay: lastCompletedDay?.toISOString() ?? null,
      })),
      totalXp: (taskXp._sum.amount ?? 0) + (achievementXp._sum.awardedXp ?? 0),
    };
  });
}

// These reads supply individual resource endpoints without assembling the
// larger planner page. Deleted quests and achievements stay hidden.
export async function listQuests() {
  return getDatabase().quest.findMany({ where: { deleted: false }, orderBy: { createdAt: "desc" } });
}

export async function listAchievements() {
  const achievements = await getDatabase().achievement.findMany({
    where: { deleted: false },
    orderBy: { createdAt: "asc" },
  });
  return achievements.map(({ earnedAt, lastCompletedDay, ...achievement }) => ({
    ...achievement,
    earnedAt: earnedAt?.toISOString() ?? null,
    lastCompletedDay: lastCompletedDay?.toISOString() ?? null,
  }));
}

/**
 * Lists available quest templates in their display order.
 * @returns Quest templates grouped by track and position.
 */
export async function listQuestTemplates() {
  return getDatabase().questTemplate.findMany({ orderBy: [{ track: "asc" }, { position: "asc" }] });
}

/**
 * Lists template IDs already accepted by the signed-in user.
 * @returns Accepted quest-template IDs for quest-log filtering.
 */
export async function listAcceptedTemplateIds() {
  const quests = await getDatabase().quest.findMany({
    where: { templateId: { not: null } },
    select: { templateId: true },
  });
  return quests.flatMap(({ templateId }) => templateId === null ? [] : [templateId]);
}

export async function getQuest(id: string) {
  return getDatabase().quest.findFirst({ where: { id, deleted: false } });
}

export async function createQuest(input: QuestInput) {
  return getDatabase().quest.create({ data: {
    title: input.title.trim(), description: input.description.trim(), kind: input.kind.trim(),
    tier: input.tier.trim(), points: input.points,
  } });
}

// A partial input updates only the fields supplied by PATCH. Check the quest
// and update it in one serializable transaction so deleted quests cannot be edited.
export async function updateQuest(id: string, input: Partial<QuestInput>) {
  const changes: Partial<QuestInput> = {};
  if (input.title !== undefined) changes.title = input.title.trim();
  if (input.description !== undefined) changes.description = input.description.trim();
  if (input.kind !== undefined) changes.kind = input.kind.trim();
  if (input.tier !== undefined) changes.tier = input.tier.trim();
  if (input.points !== undefined) changes.points = input.points;
  if (!Object.keys(changes).length) throw new Error("Provide at least one quest field.");
  return serializableTransaction(async (client) => {
    const quest = await client.quest.findUnique({ where: { id } });
    if (!quest || quest.deleted) throw new Error("That quest no longer exists.");
    return client.quest.update({ where: { id }, data: changes });
  });
}

export async function acceptTemplate(templateId: string) {
  return serializableTransaction(async (client) => {
    const template = await client.questTemplate.findUnique({ where: { id: templateId } });
    if (!template) throw new Error("That quest template no longer exists.");
    const existing = await client.quest.findUnique({ where: { templateId } });
    if (existing) throw new Error("That quest is already in your quest list.");
    await client.quest.create({ data: {
      templateId,
      title: template.title,
      description: template.description,
      kind: template.kind,
      tier: template.tier,
      points: template.points,
    } });
  });
}

export async function completeQuest(id: string) {
  return serializableTransaction(async (client) => {
    const quest = await client.quest.findUnique({ where: { id } });
    if (!quest || quest.deleted) throw new Error("That quest no longer exists.");
    if (quest.completedAt) throw new Error("That quest is already complete.");
    await client.quest.update({ where: { id }, data: { completedAt: new Date() } });
    await awardTaskPoints(client, `quest:${id}`, dateKey(new Date()), quest.points);
  });
}

export async function deleteQuest(id: string) {
  const result = await getDatabase().quest.updateMany({ where: { id, deleted: false }, data: { deleted: true } });
  if (result.count !== 1) throw new Error("That quest no longer exists.");
}
