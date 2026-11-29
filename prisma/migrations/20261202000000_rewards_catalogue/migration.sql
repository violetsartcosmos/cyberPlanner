CREATE TABLE "rewards" (
  "id" TEXT PRIMARY KEY,
  "title" TEXT NOT NULL,
  "cost" INTEGER NOT NULL,
  "position" INTEGER NOT NULL,
  "deleted" BOOLEAN NOT NULL DEFAULT FALSE,
  "created_at" TIMESTAMPTZ(6) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT "rewards_cost_check" CHECK ("cost" > 0),
  CONSTRAINT "rewards_position_check" CHECK ("position" >= 0),
  CONSTRAINT "rewards_position_key" UNIQUE ("position")
);

INSERT INTO "rewards" ("id", "title", "cost", "position") VALUES
  ('snacks', 'Snacks', 50, 0),
  ('game-time', 'Game time', 100, 1),
  ('tv-time', 'TV time', 80, 2),
  ('scroll-time', 'Scroll time', 50, 3),
  ('small-treat', 'Buy something small', 300, 4),
  ('takeout', 'Order pizza or food', 400, 5),
  ('paint', 'Paint', 150, 6),
  ('self-care', 'Self-care', 150, 7),
  ('movie-night', 'Movie night', 200, 8),
  ('planner-supplies', 'Planner supplies', 250, 9),
  ('day-trip', 'Day trip', 800, 10),
  ('stickers', 'Stickers', 100, 11);
