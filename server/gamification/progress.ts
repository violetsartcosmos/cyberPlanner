import type { Prisma } from "../generated/prisma/client";
import type { EarnedAchievement } from "../../shared/planner/gamification";
import { databaseDate } from "../db/client";

type AchievementRow = Prisma.AchievementGetPayload<object>;

const dayMilliseconds = 24 * 60 * 60 * 1_000;

export function earnedAchievementSummary(
  achievement: AchievementRow,
): EarnedAchievement {
  return {
    id: achievement.id,
    title: achievement.title,
    icon: achievement.icon,
    xp: achievement.xp,
  };
}

export function uniqueEarnedAchievements(achievements: EarnedAchievement[]) {
  return [...new Map(achievements.map((achievement) => [achievement.id, achievement])).values()];
}

/**
 * Advances points achievements after a new append-only award is written.
 * @param client - The active database transaction.
 * @param amount - The number of newly awarded points.
 * @returns Points achievements earned by this update.
 */
export async function advancePointAchievements(
  client: Prisma.TransactionClient,
  amount: number,
) {
  if (amount <= 0) return [];
  const achievements = await client.achievement.findMany({
    where: { deleted: false, tracking: "points", earnedAt: null },
  });
  const earnedAchievements: EarnedAchievement[] = [];
  for (const achievement of achievements) {
    const current = Math.min(achievement.current + amount, achievement.target);
    const earned = current >= achievement.target;
    await client.achievement.update({
      where: { id: achievement.id },
      data: {
        current,
        ...(earned ? { earnedAt: new Date(), awardedXp: achievement.xp } : {}),
      },
    });
    if (earned) earnedAchievements.push(earnedAchievementSummary(achievement));
  }
  return earnedAchievements;
}

function milestoneProgress(achievement: AchievementRow, current: number, best: number) {
  if (!achievement.milestoneInterval || achievement.milestoneInterval < 1) {
    throw new Error("Stored achievement milestone interval is invalid.");
  }
  const milestones = best >= achievement.target
    ? Math.floor((best - achievement.target) / achievement.milestoneInterval) + 1
    : 0;
  return {
    current: Math.min(current, achievement.target + milestones * achievement.milestoneInterval),
    target: achievement.target + milestones * achievement.milestoneInterval,
    earnedAt: milestones ? achievement.earnedAt ?? new Date() : achievement.earnedAt,
    awardedXp: achievement.awardedXp + milestones * achievement.xp,
    milestones,
  };
}

function nextStreakProgress(
  achievement: AchievementRow,
  day: Date,
  completed: boolean,
) {
  const lastCompletedDay = achievement.lastCompletedDay;
  if (completed) {
    if (!lastCompletedDay) {
      return { current: 1, best: Math.max(1, achievement.bestStreak), lastCompletedDay: day };
    }
    if (lastCompletedDay.getTime() === day.getTime()) {
      return {
        current: achievement.current,
        best: achievement.bestStreak,
        lastCompletedDay,
      };
    }
    const difference = day.getTime() - lastCompletedDay.getTime();
    const current = difference === dayMilliseconds ? achievement.current + 1 : 1;
    return {
      current,
      best: Math.max(current, achievement.bestStreak),
      lastCompletedDay: day,
    };
  }
  if (!lastCompletedDay || lastCompletedDay.getTime() !== day.getTime()) return null;
  const current = Math.max(0, achievement.current - 1);
  return {
    current,
    best: achievement.bestStreak,
    lastCompletedDay: current > 0 ? new Date(day.getTime() - dayMilliseconds) : null,
  };
}

/**
 * Applies one routine or activity streak event to persisted achievement state.
 * @param client - The active database transaction.
 * @param day - The planner date of the completion change.
 * @param completed - Whether the date became complete or incomplete.
 * @param taskId - The routine task ID, or null for overall activity.
 * @returns Achievements that crossed a new milestone.
 */
export async function advanceStreakAchievements(
  client: Prisma.TransactionClient,
  day: string,
  completed: boolean,
  taskId: string | null,
) {
  const tracking = taskId === null ? "activity_streak" : "streak";
  const achievements = await client.achievement.findMany({
    where: {
      deleted: false,
      tracking,
      taskId,
    },
  });
  const earnedAchievements: EarnedAchievement[] = [];
  for (const achievement of achievements) {
    const streak = nextStreakProgress(achievement, databaseDate(day), completed);
    if (!streak) continue;
    const progress = milestoneProgress(achievement, streak.current, streak.best);
    await client.achievement.update({
      where: { id: achievement.id },
      data: {
        current: progress.current,
        bestStreak: streak.best,
        lastCompletedDay: streak.lastCompletedDay,
        target: progress.target,
        earnedAt: progress.earnedAt,
        awardedXp: progress.awardedXp,
      },
    });
    if (progress.milestones) {
      earnedAchievements.push(earnedAchievementSummary(achievement));
    }
  }
  return earnedAchievements;
}

