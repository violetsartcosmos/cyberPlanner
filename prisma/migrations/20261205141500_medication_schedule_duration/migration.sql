ALTER TABLE "medication_schedules"
  ADD COLUMN "duration_minutes" INTEGER NOT NULL DEFAULT 10;

ALTER TABLE "medication_schedules"
  ADD CONSTRAINT "medication_schedules_duration_minutes_check"
  CHECK ("duration_minutes" > 0);
