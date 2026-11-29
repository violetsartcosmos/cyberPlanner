import type { Prisma } from "../generated/prisma/client";
import { databaseDate, getDatabase, serializableTransaction } from "../db/client";
import type { ExternalTask } from "../../shared/planner/types";
import { advancePointAchievements } from "../gamification/progress";
import type { Reward } from "../../shared/planner/definitions";

export type RewardInput = Pick<Reward, "title" | "cost">;

const rewardSelect = { id: true, title: true, cost: true } as const;

export class RewardError extends Error {
  status: 400 | 404;

  /**
   * Marks a reward input or availability failure for the HTTP route.
   * @param message - The client-facing error text.
   * @param status - The documented response status.
   */
  constructor(message: string, status: 400 | 404) {
    super(message);
    this.status = status;
  }
}

/**
 * Validates and normalizes the supplied reward fields.
 * @param input - The reward fields to change.
 * @returns The normalized non-empty change set.
 */
function rewardChanges(input: Partial<RewardInput>) {
  const changes: Partial<RewardInput> = {};
  if (input.title !== undefined) {
    const title = input.title.trim();
    if (!title) throw new RewardError("Reward title is required.", 400);
    changes.title = title;
  }
  if (input.cost !== undefined) {
    if (!Number.isInteger(input.cost) || input.cost <= 0) {
      throw new RewardError("Reward cost must be a positive integer.", 400);
    }
    changes.cost = input.cost;
  }
  if (!Object.keys(changes).length) throw new RewardError("Provide at least one reward field.", 400);
  return changes;
}

/**
 * Lists active rewards from least to most expensive.
 * @returns Active reward IDs, titles, and costs.
 */
export async function listRewards() {
  return getDatabase().reward.findMany({
    where: { deleted: false },
    orderBy: [{ cost: "asc" }, { title: "asc" }],
    select: rewardSelect,
  });
}

/**
 * Reads one active reward.
 * @param id - The reward ID.
 * @returns The reward, or null when it is unavailable.
 */
export async function getReward(id: string) {
  return getDatabase().reward.findFirst({
    where: { id, deleted: false },
    select: rewardSelect,
  });
}

/**
 * Creates a reward in the active catalogue.
 * @param input - The reward title and point cost.
 * @returns The created reward.
 */
export async function createReward(input: RewardInput) {
  const changes = rewardChanges(input);
  return getDatabase().reward.create({
    data: {
      title: changes.title!,
      cost: changes.cost!,
    },
    select: rewardSelect,
  });
}

/**
 * Renames or reprices an active reward.
 * @param id - The reward ID.
 * @param input - The supplied reward fields.
 * @returns The updated reward.
 */
export async function updateReward(id: string, input: Partial<RewardInput>) {
  const changes = rewardChanges(input);
  return serializableTransaction(async (client) => {
    const reward = await client.reward.findUnique({ where: { id } });
    if (!reward || reward.deleted) throw new RewardError("That reward is not available.", 404);
    return client.reward.update({ where: { id }, data: changes, select: rewardSelect });
  });
}

/**
 * Soft-deletes an active reward.
 * @param id - The reward ID.
 * @returns Nothing.
 */
export async function deleteReward(id: string) {
  const result = await getDatabase().reward.updateMany({
    where: { id, deleted: false },
    data: { deleted: true },
  });
  if (result.count !== 1) throw new RewardError("That reward is not available.", 404);
}

export async function awardTaskPoints(
  client: Prisma.TransactionClient,
  taskKey: string,
  taskDate: string,
  amount = 10,
) {
  const award = await client.pointLedger.createMany({
    data: [{ amount, entryType: "earn", taskKey, taskDate: databaseDate(taskDate) }],
    skipDuplicates: true,
  });
  if (award.count) {
    await client.gamificationState.upsert({
      where: { singleton: true },
      create: { singleton: true, earnedPoints: amount },
      update: { earnedPoints: { increment: amount } },
    });
  }
  const earnedAchievements = award.count
    ? await advancePointAchievements(client, amount)
    : [];
  return { awarded: award.count === 1, earnedAchievements };
}

export async function getPointsSummary(date: string, tasks?: readonly ExternalTask[]) {
  const db = getDatabase();
  const [total, today, earned, redemptions] = await db.$transaction([
    db.pointLedger.aggregate({ _sum: { amount: true } }),
    db.pointLedger.aggregate({
      where: { entryType: "earn", taskDate: databaseDate(date) },
      _sum: { amount: true },
    }),
    db.pointLedger.findMany({
      where: {
        entryType: "earn",
        ...(tasks && { OR: [
          { taskKey: { startsWith: `builtin:${date}:` } },
          { taskKey: { in: tasks.map((task) => `external:${task.source}:${task.externalId}`) } },
        ] }),
      },
      select: { taskKey: true },
    }),
    db.pointLedger.findMany({
      where: { entryType: "spend" },
      orderBy: { createdAt: "desc" },
      take: 10,
    }),
  ], { isolationLevel: "RepeatableRead" });
  return {
    balance: total._sum.amount ?? 0,
    todayPoints: today._sum.amount ?? 0,
    earnedTaskKeys: earned.map((row) => {
      if (row.taskKey === null) throw new Error("Point award is missing its task key.");
      return row.taskKey;
    }),
    redemptions: redemptions.map((row) => {
      if (row.rewardId === null || row.rewardName === null) {
        throw new Error("Point redemption is missing its reward details.");
      }
      return {
        rewardId: row.rewardId,
        rewardName: row.rewardName,
        amount: -row.amount,
        createdAt: row.createdAt.toISOString(),
      };
    }),
  };
}

/**
 * Loads the current balance needed by the shared app shell.
 * @returns The current balance.
 */
export async function getSessionBalance() {
  const db = getDatabase();
  const total = await db.pointLedger.aggregate({ _sum: { amount: true } });
  return { balance: total._sum.amount ?? 0 };
}

export async function redeemReward(reward: {
  id: string;
  name: string;
  cost: number;
}) {
  return serializableTransaction(async (client) => {
    const result = await client.pointLedger.aggregate({ _sum: { amount: true } });
    const balance = result._sum.amount ?? 0;
    if (balance < reward.cost) return { balance, redeemed: false };
    await client.pointLedger.create({
      data: {
        amount: -reward.cost,
        entryType: "spend",
        rewardId: reward.id,
        rewardName: reward.name,
      },
    });
    return { balance: balance - reward.cost, redeemed: true };
  });
}
