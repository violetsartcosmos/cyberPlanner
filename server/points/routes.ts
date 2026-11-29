import { Hono } from "hono";
import { isValidDateKey } from "../../shared/planner/utils";
import { noStore, reportServerError, requireSignIn } from "../http";
import {
  createReward, deleteReward, getPointsSummary, getReward, listRewards, redeemReward, updateReward,
  RewardError,
  type RewardInput,
} from "./service";

export const pointsRoutes = new Hono();

pointsRoutes.get("/points", noStore, requireSignIn, async (context) => {
  const date = context.req.query("date");
  if (!date || !isValidDateKey(date)) return context.json({ error: "That planner date is invalid." }, 400);
  try {
    return context.json(await getPointsSummary(date));
  } catch (error) {
    return reportServerError(context, error, "Could not load points.");
  }
});

pointsRoutes.get("/rewards", noStore, requireSignIn, async (context) => {
  try {
    return context.json(await listRewards());
  } catch (error) {
    return reportServerError(context, error, "Could not load rewards.");
  }
});

pointsRoutes.get("/rewards/:id", noStore, requireSignIn, async (context) => {
  try {
    const reward = await getReward(context.req.param("id"));
    if (!reward) return context.json({ error: "That reward is not available." }, 404);
    return context.json(reward);
  } catch (error) {
    return reportServerError(context, error, "Could not load reward.");
  }
});

pointsRoutes.post("/rewards", noStore, requireSignIn, async (context) => {
  const input = await context.req.json<RewardInput>();
  try {
    return context.json(await createReward(input), 201);
  } catch (error) {
    if (error instanceof RewardError) return context.json({ error: error.message }, error.status);
    return reportServerError(context, error, "Could not create reward.");
  }
});

pointsRoutes.patch("/rewards/:id", noStore, requireSignIn, async (context) => {
  const input = await context.req.json<Partial<RewardInput>>();
  try {
    return context.json(await updateReward(context.req.param("id"), input));
  } catch (error) {
    if (error instanceof RewardError) return context.json({ error: error.message }, error.status);
    return reportServerError(context, error, "Could not update reward.");
  }
});

pointsRoutes.delete("/rewards/:id", noStore, requireSignIn, async (context) => {
  try {
    await deleteReward(context.req.param("id"));
    return context.body(null, 204);
  } catch (error) {
    if (error instanceof RewardError) return context.json({ error: error.message }, error.status);
    return reportServerError(context, error, "Could not delete reward.");
  }
});

pointsRoutes.post("/rewards/:id/redemptions", noStore, requireSignIn, async (context) => {
  try {
    const reward = await getReward(context.req.param("id"));
    if (!reward) return context.json({ error: "That reward is not available." }, 404);
    const result = await redeemReward({ id: reward.id, name: reward.title, cost: reward.cost });
    if (!result.redeemed) {
      return context.json({ error: `You need ${reward.cost - result.balance} more points for ${reward.title}.` }, 409);
    }
    return context.json({ rewardId: reward.id, balance: result.balance }, 201);
  } catch (error) {
    return reportServerError(context, error, "Could not redeem reward.");
  }
});
