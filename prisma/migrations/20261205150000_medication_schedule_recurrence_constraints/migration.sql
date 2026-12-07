ALTER TABLE "medication_schedules"
  ADD CONSTRAINT "medication_schedules_interval_required_check"
    CHECK ("frequency" <> 'interval' OR "interval_minutes" IS NOT NULL),
  ADD CONSTRAINT "medication_schedules_weekly_days_required_check"
    CHECK ("frequency" <> 'weekly' OR cardinality("repeat_days") > 0),
  ADD CONSTRAINT "medication_schedules_weekday_values_check"
    CHECK ("repeat_days" <@ ARRAY[0, 1, 2, 3, 4, 5, 6]);
