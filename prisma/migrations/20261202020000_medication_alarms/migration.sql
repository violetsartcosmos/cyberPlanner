CREATE TABLE "medications" (
  "id" UUID PRIMARY KEY,
  "source_key" TEXT NOT NULL UNIQUE,
  "display_name" TEXT NOT NULL,
  "medical_name" TEXT NOT NULL,
  "dosage_text" TEXT NOT NULL,
  "instructions" TEXT NOT NULL DEFAULT '',
  "source_notes" TEXT NOT NULL DEFAULT '',
  "critical" BOOLEAN NOT NULL DEFAULT FALSE,
  "active" BOOLEAN NOT NULL DEFAULT TRUE,
  "review_required" BOOLEAN NOT NULL DEFAULT TRUE,
  "created_at" TIMESTAMPTZ(6) NOT NULL DEFAULT NOW(),
  "updated_at" TIMESTAMPTZ(6) NOT NULL
);

CREATE TABLE "medication_refills" (
  "id" UUID PRIMARY KEY,
  "medication_id" UUID NOT NULL UNIQUE,
  "quantity_on_hand" INTEGER NOT NULL CHECK ("quantity_on_hand" >= 0),
  "refill_quantity" INTEGER CHECK ("refill_quantity" IS NULL OR "refill_quantity" > 0),
  "units_per_dose" INTEGER NOT NULL DEFAULT 1 CHECK ("units_per_dose" > 0),
  "low_stock_quantity" INTEGER NOT NULL DEFAULT 0 CHECK ("low_stock_quantity" >= 0),
  "refill_by" DATE,
  "refills_remaining" INTEGER CHECK ("refills_remaining" IS NULL OR "refills_remaining" >= 0),
  CONSTRAINT "medication_refills_medication_id_fkey"
    FOREIGN KEY ("medication_id") REFERENCES "medications"("id") ON DELETE CASCADE ON UPDATE CASCADE
);

CREATE TABLE "medication_schedules" (
  "id" UUID PRIMARY KEY,
  "medication_id" UUID NOT NULL,
  "name" TEXT NOT NULL,
  "frequency" TEXT NOT NULL CHECK ("frequency" IN ('daily', 'every_other_day', 'weekly', 'interval')),
  "interval_minutes" INTEGER CHECK ("interval_minutes" IS NULL OR "interval_minutes" > 0),
  "repeat_days" INTEGER[] NOT NULL,
  "local_time" TEXT NOT NULL,
  "time_zone" TEXT NOT NULL,
  "start_date" DATE NOT NULL,
  "end_date" DATE,
  "severity" INTEGER NOT NULL DEFAULT 1 CHECK ("severity" BETWEEN 1 AND 3),
  "recheck_minutes" INTEGER NOT NULL DEFAULT 15 CHECK ("recheck_minutes" > 0),
  "sound" TEXT NOT NULL DEFAULT 'default',
  "enabled" BOOLEAN NOT NULL DEFAULT FALSE,
  "google_event_id" TEXT,
  "created_at" TIMESTAMPTZ(6) NOT NULL DEFAULT NOW(),
  "updated_at" TIMESTAMPTZ(6) NOT NULL,
  CONSTRAINT "medication_schedules_medication_id_fkey"
    FOREIGN KEY ("medication_id") REFERENCES "medications"("id") ON DELETE CASCADE ON UPDATE CASCADE
);

CREATE INDEX "medication_schedules_medication_id_enabled_idx"
  ON "medication_schedules" ("medication_id", "enabled");

CREATE TABLE "medication_occurrences" (
  "id" UUID PRIMARY KEY,
  "medication_id" UUID NOT NULL,
  "schedule_id" UUID NOT NULL,
  "scheduled_at" TIMESTAMPTZ(6) NOT NULL,
  "severity" INTEGER NOT NULL DEFAULT 1 CHECK ("severity" BETWEEN 1 AND 3),
  "next_check_at" TIMESTAMPTZ(6) NOT NULL,
  "last_notified_at" TIMESTAMPTZ(6),
  "snoozed_until" TIMESTAMPTZ(6),
  "acknowledged_at" TIMESTAMPTZ(6),
  "created_at" TIMESTAMPTZ(6) NOT NULL DEFAULT NOW(),
  CONSTRAINT "medication_occurrences_schedule_id_scheduled_at_key"
    UNIQUE ("schedule_id", "scheduled_at"),
  CONSTRAINT "medication_occurrences_medication_id_fkey"
    FOREIGN KEY ("medication_id") REFERENCES "medications"("id") ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT "medication_occurrences_schedule_id_fkey"
    FOREIGN KEY ("schedule_id") REFERENCES "medication_schedules"("id") ON DELETE CASCADE ON UPDATE CASCADE
);

CREATE INDEX "medication_occurrences_next_check_at_acknowledged_at_idx"
  ON "medication_occurrences" ("next_check_at", "acknowledged_at");

CREATE TABLE "medication_doses" (
  "id" UUID PRIMARY KEY,
  "medication_id" UUID NOT NULL,
  "occurrence_id" UUID UNIQUE,
  "taken_at" TIMESTAMPTZ(6) NOT NULL DEFAULT NOW(),
  "quantity" INTEGER NOT NULL DEFAULT 1 CHECK ("quantity" > 0),
  "note" TEXT NOT NULL DEFAULT '',
  CONSTRAINT "medication_doses_medication_id_fkey"
    FOREIGN KEY ("medication_id") REFERENCES "medications"("id") ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT "medication_doses_occurrence_id_fkey"
    FOREIGN KEY ("occurrence_id") REFERENCES "medication_occurrences"("id") ON DELETE SET NULL ON UPDATE CASCADE
);

CREATE INDEX "medication_doses_medication_id_taken_at_idx"
  ON "medication_doses" ("medication_id", "taken_at");

CREATE TABLE "medication_deliveries" (
  "id" UUID PRIMARY KEY,
  "occurrence_id" UUID NOT NULL,
  "channel" TEXT NOT NULL CHECK ("channel" IN ('browser', 'email', 'calendar')),
  "severity" INTEGER NOT NULL CHECK ("severity" BETWEEN 1 AND 3),
  "delivered_at" TIMESTAMPTZ(6) NOT NULL DEFAULT NOW(),
  "external_id" TEXT,
  CONSTRAINT "medication_deliveries_occurrence_id_channel_severity_key"
    UNIQUE ("occurrence_id", "channel", "severity"),
  CONSTRAINT "medication_deliveries_occurrence_id_fkey"
    FOREIGN KEY ("occurrence_id") REFERENCES "medication_occurrences"("id") ON DELETE CASCADE ON UPDATE CASCADE
);
