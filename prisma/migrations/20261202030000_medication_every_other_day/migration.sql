ALTER TABLE "medication_schedules"
  DROP CONSTRAINT "medication_schedules_frequency_check";

ALTER TABLE "medication_schedules"
  ADD CONSTRAINT "medication_schedules_frequency_check"
  CHECK ("frequency" IN ('daily', 'every_other_day', 'weekly', 'interval'));
