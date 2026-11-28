import type { Prisma } from "../generated/prisma/client";
import { databaseDate, getDatabase, serializableTransaction } from "../db/client";
import type { ExternalTask } from "../../shared/planner/types";
import { advancePointAchievements } from "../gamification/progress";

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
