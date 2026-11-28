import { databaseDate, getDatabase, serializableTransaction } from "../db/client";
import { awardTaskPoints } from "../points/service";
import { routinePoints, type RoutineKind } from "../../shared/planner/routines";
import { findRoutine } from "./definitions";
import {
  advanceStreakAchievements,
  uniqueEarnedAchievements,
} from "../gamification/progress";
import type { EarnedAchievement } from "../../shared/planner/gamification";

export async function listRoutineCompletions() {
  return getDatabase().routineTaskCompletion.findMany({ orderBy: [{ day: "asc" }, { taskId: "asc" }] });
}

export async function getRoutineCompletions(date: string) {
  const completions = await getDatabase().routineTaskCompletion.findMany({
    where: { day: databaseDate(date) }, orderBy: { taskId: "asc" }, select: { taskId: true },
  });
  return completions.map((completion) => String(completion.taskId));
}

export async function setRoutineCompletion(date: string, taskId: string, completed: boolean) {
  const day = databaseDate(date);
  return serializableTransaction(async (client) => {
    const routine = await findRoutine(client, date, taskId);
    if (!routine) throw new Error("That planner task is invalid.");
    const completedOnDay = await client.routineTaskCompletion.count({
      where: { day },
    });
    let completionChanged = false;
    if (completed) {
      const inserted = await client.routineTaskCompletion.createMany({
        data: [{ day, taskId: routine.id }],
        skipDuplicates: true,
      });
      completionChanged = inserted.count === 1;
    } else {
      const deleted = await client.routineTaskCompletion.deleteMany({
        where: { day, taskId: routine.id },
      });
      completionChanged = deleted.count === 1;
    }
    const checkedTaskIds = (await client.routineTaskCompletion.findMany({
      where: { day }, orderBy: { taskId: "asc" }, select: { taskId: true },
    })).map((completion) => String(completion.taskId));
    let earnedAchievements: EarnedAchievement[] = [];
    if (completed) {
      const award = await awardTaskPoints(client, `builtin:${date}:${taskId}`, date, routine.points);
      earnedAchievements = award.earnedAchievements;
    }
    if (completionChanged) {
      earnedAchievements.push(
        ...await advanceStreakAchievements(client, date, completed, taskId),
      );
      const remainingOnDay = await client.routineTaskCompletion.count({
        where: { day },
      });
      if ((completed && completedOnDay === 0) || (!completed && remainingOnDay === 0)) {
        earnedAchievements.push(
          ...await advanceStreakAchievements(client, date, completed, null),
        );
      }
    }
    return { checkedTaskIds, earnedAchievements: uniqueEarnedAchievements(earnedAchievements) };
  });
}

export async function updateRoutineKind(id: number, kind: RoutineKind) {
  const result = await getDatabase().routineTask.updateMany({
    where: { id },
    data: { kind, points: routinePoints[kind] },
  });
  return result.count === 1;
}
