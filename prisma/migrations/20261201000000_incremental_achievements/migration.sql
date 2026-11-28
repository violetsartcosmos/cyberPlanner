ALTER TABLE "achievements"
  ADD COLUMN "best_streak" INTEGER NOT NULL DEFAULT 0,
  ADD COLUMN "last_completed_day" DATE;

ALTER TABLE "achievements"
  ADD CONSTRAINT "achievements_best_streak_check"
  CHECK ("best_streak" >= 0);

CREATE TABLE "gamification_state" (
  "singleton" BOOLEAN PRIMARY KEY DEFAULT TRUE,
  "earned_points" INTEGER NOT NULL DEFAULT 0,
  CONSTRAINT "gamification_state_singleton_check" CHECK ("singleton"),
  CONSTRAINT "gamification_state_earned_points_check" CHECK ("earned_points" >= 0)
);

INSERT INTO "gamification_state" ("singleton", "earned_points")
SELECT TRUE, COALESCE(SUM("amount"), 0)
FROM "point_ledger"
WHERE "entry_type" = 'earn';
