from datetime import date

from app.achievements import advance_point_achievements, advance_streak_achievements


class AchievementCursor:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class AchievementConnection:
    def __init__(self, achievement):
        self.achievement = achievement

    def execute(self, query, params=()):
        statement = " ".join(query.split())
        if statement.startswith("INSERT INTO gamification_state"):
            return AchievementCursor([])
        if statement.startswith("SELECT * FROM achievements"):
            return AchievementCursor([self.achievement])
        if statement.startswith("UPDATE achievements"):
            if self.achievement["tracking"] == "points":
                amount = params[0]
                earned = self.achievement["current"] + amount >= self.achievement["target"]
                self.achievement["current"] = min(
                    self.achievement["current"] + amount,
                    self.achievement["target"],
                )
                if earned:
                    self.achievement["unlocked_at"] = object()
                    self.achievement["awarded_xp"] = self.achievement["xp"]
                return AchievementCursor(
                    [{
                        "id": self.achievement["id"],
                        "title": self.achievement["title"],
                        "icon": self.achievement["icon"],
                        "xp": self.achievement["xp"],
                        "unlocked_at": self.achievement["unlocked_at"],
                    }]
                )
            else:
                (
                    current,
                    best,
                    last_completed_day,
                    target,
                    milestones,
                    awarded_xp,
                    _,
                ) = params
                self.achievement["current"] = current
                self.achievement["target"] = target
                self.achievement["best_streak"] = best
                self.achievement["last_completed_day"] = last_completed_day
                if milestones:
                    self.achievement["unlocked_at"] = object()
                self.achievement["awarded_xp"] = awarded_xp
            return AchievementCursor([])
        raise AssertionError(f"Unexpected query: {statement}")


# Verify a points achievement advances from an inserted award once.
def test_point_achievement_increments_and_earns_once():
    achievement = {
        "id": "points",
        "title": "Points",
        "icon": "award",
        "tracking": "points",
        "current": 90,
        "target": 100,
        "xp": 25,
        "unlocked_at": None,
        "awarded_xp": 0,
    }
    connection = AchievementConnection(achievement)

    assert advance_point_achievements(connection, 10) == [{
        "id": "points",
        "title": "Points",
        "icon": "award",
        "xp": 25,
    }]
    assert achievement["current"] == 100
    assert achievement["awarded_xp"] == 25


# Verify streak progress is stored and the latest day's uncheck subtracts one.
def test_streak_achievement_increments_and_unchecks_latest_day():
    achievement = {
        "id": "streak",
        "title": "Streak",
        "icon": "flame",
        "tracking": "streak",
        "current": 0,
        "target": 3,
        "milestone_interval": 3,
        "best_streak": 0,
        "last_completed_day": None,
        "xp": 50,
        "unlocked_at": None,
        "awarded_xp": 0,
    }
    connection = AchievementConnection(achievement)

    advance_streak_achievements(connection, date(2026, 11, 20), True, ["3"])
    advance_streak_achievements(connection, date(2026, 11, 21), True, ["3"])
    assert advance_streak_achievements(
        connection, date(2026, 11, 22), True, ["3"]
    ) == [{
        "id": "streak",
        "title": "Streak",
        "icon": "flame",
        "xp": 50,
    }]
    assert achievement["target"] == 6
    assert achievement["awarded_xp"] == 50

    advance_streak_achievements(connection, date(2026, 11, 22), False, ["3"])
    assert achievement["current"] == 2
    assert achievement["best_streak"] == 3
    assert achievement["last_completed_day"] == date(2026, 11, 21)
