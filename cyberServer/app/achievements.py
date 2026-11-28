from datetime import date, timedelta
from typing import TypedDict
from uuid import uuid4

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StrictInt, StrictStr

from app.database import get_connection


# Describe the achievement fields accepted by the API.
class AchievementInput(BaseModel):
    title: StrictStr
    description: StrictStr
    category: StrictStr
    tier: StrictStr
    xp: StrictInt
    target: StrictInt
    tracking: StrictStr
    taskId: StrictStr | None = None
    reward: StrictStr | None = None


class EarnedAchievement(TypedDict):
    id: str
    title: str
    icon: str
    xp: int


router = APIRouter(prefix="/api/achievements", tags=["achievements"])


# Build the small achievement object returned by mutation responses.
# @param row - One persisted achievement row.
# @returns The fields needed to render an achievement notification.
def earned_achievement_summary(row: dict[str, object]) -> EarnedAchievement:
    return {
        "id": str(row["id"]),
        "title": str(row["title"]),
        "icon": str(row["icon"]),
        "xp": int(row["xp"]),
    }


# Remove duplicate achievements while preserving their first response order.
# @param achievements - Achievement summaries collected from one mutation.
# @returns One summary per achievement ID.
def unique_earned_achievements(
    achievements: list[EarnedAchievement],
) -> list[EarnedAchievement]:
    return list({achievement["id"]: achievement for achievement in achievements}.values())


# Add newly awarded points to active point achievements.
# @param connection - The completion transaction's database connection.
# @param amount - The points inserted by this completion.
# @returns Achievement summaries earned by this update.
def advance_point_achievements(
    connection: psycopg.Connection, amount: int
) -> list[EarnedAchievement]:
    connection.execute(
        """
        INSERT INTO gamification_state (singleton, earned_points)
        VALUES (TRUE, %s)
        ON CONFLICT (singleton)
        DO UPDATE SET earned_points = gamification_state.earned_points + %s
        """,
        (amount, amount),
    )
    rows = connection.execute(
        """
        UPDATE achievements
        SET current = LEAST(current + %s, target),
            unlocked_at = CASE
                WHEN current + %s >= target THEN NOW()
                ELSE unlocked_at
            END,
            awarded_xp = CASE
                WHEN current + %s >= target THEN xp
                ELSE awarded_xp
            END
        WHERE deleted = FALSE
          AND tracking = 'points'
          AND unlocked_at IS NULL
        RETURNING id, title, icon, xp, unlocked_at
        """,
        (amount, amount, amount),
    ).fetchall()
    return [
        earned_achievement_summary(row)
        for row in rows
        if row["unlocked_at"] is not None
    ]


# Update routine and app-wide activity streaks together.
# @param connection - The completion transaction's database connection.
# @param completed_day - The date being checked or unchecked.
# @param completed - Whether the routine is now complete.
# @param task_ids - Routine IDs and None for the activity streak.
# @returns Achievement summaries that crossed a milestone.
def advance_streak_achievements(
    connection: psycopg.Connection,
    completed_day: date,
    completed: bool,
    task_ids: list[str | None],
) -> list[EarnedAchievement]:
    routine_task_ids = [task_id for task_id in task_ids if task_id is not None]
    achievements = connection.execute(
        """
        SELECT *
        FROM achievements
        WHERE deleted = FALSE
          AND (
              (tracking = 'activity_streak' AND %s)
              OR (tracking = 'streak' AND task_id = ANY(%s))
          )
        """,
        (None in task_ids, routine_task_ids),
    ).fetchall()
    earned_achievements: list[EarnedAchievement] = []
    for achievement in achievements:
        previous_day = achievement["last_completed_day"]
        if completed and previous_day == completed_day:
            continue
        if not completed and previous_day != completed_day:
            continue

        if completed:
            current = (
                achievement["current"] + 1
                if previous_day == completed_day - timedelta(days=1)
                else 1
            )
            best = max(achievement["best_streak"], current)
            last_day = completed_day
        else:
            current = max(0, achievement["current"] - 1)
            best = achievement["best_streak"]
            last_day = completed_day - timedelta(days=1) if current else None

        interval = achievement["milestone_interval"]
        milestones = (
            (best - achievement["target"]) // interval + 1
            if best >= achievement["target"]
            else 0
        )
        target = achievement["target"] + milestones * interval
        connection.execute(
            """
            UPDATE achievements
            SET current = %s,
                best_streak = %s,
                last_completed_day = %s,
                target = %s,
                unlocked_at = CASE
                    WHEN %s > 0 THEN COALESCE(unlocked_at, NOW())
                    ELSE unlocked_at
                END,
                awarded_xp = awarded_xp + %s
            WHERE id = %s
            """,
            (
                min(current, target),
                best,
                last_day,
                target,
                milestones,
                milestones * achievement["xp"],
                achievement["id"],
            ),
        )
        if milestones:
            earned_achievements.append(earned_achievement_summary(achievement))
    return earned_achievements


# Convert PostgreSQL achievement fields to the API's camel-case shape.
# @param row - One achievement row.
# @returns The achievement JSON object.
def achievement_json(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": row["id"],
        "title": row["title"],
        "description": row["description"],
        "category": row["category"],
        "tier": row["tier"],
        "xp": row["xp"],
        "target": row["target"],
        "current": row["current"],
        "icon": row["icon"],
        "tracking": row["tracking"],
        "taskId": row["task_id"],
        "milestoneInterval": row["milestone_interval"],
        "bestStreak": row["best_streak"],
        "lastCompletedDay": (
            row["last_completed_day"].isoformat()
            if row["last_completed_day"] is not None
            else None
        ),
        "reward": row["reward"],
        "earnedAt": row["unlocked_at"].isoformat() if row["unlocked_at"] else None,
        "awardedXp": row["awarded_xp"],
        "deleted": row["deleted"],
        "createdAt": row["created_at"].isoformat(),
    }


# List persisted achievements without recalculating progress.
# @param connection - The database connection supplied for this request.
# @returns Active achievements in creation order.
@router.get("")
def list_achievements(
    connection: psycopg.Connection = Depends(get_connection),
) -> list[dict[str, object]]:
    rows = connection.execute(
        "SELECT * FROM achievements WHERE deleted = FALSE ORDER BY created_at ASC"
    ).fetchall()
    return [achievement_json(row) for row in rows]


# Create an achievement and copy the user's persisted lifetime points.
# @param body - The achievement definition supplied by the client.
# @param connection - The database connection supplied for this request.
# @returns The saved achievement and any already-earned points milestone.
@router.post("", status_code=201)
def create_achievement(
    body: AchievementInput,
    connection: psycopg.Connection = Depends(get_connection),
) -> dict[str, object]:
    from app.tasks import parse_id

    tracking = body.tracking.strip()
    task_id = body.taskId.strip() if tracking == "streak" and body.taskId else None
    if tracking == "streak":
        routine_id = parse_id(task_id) if task_id else None
        routine = connection.execute(
            "SELECT 1 FROM routine_tasks WHERE id = %s AND list IN ('morning', 'night')",
            (routine_id,),
        ).fetchone()
        if routine is None:
            raise HTTPException(status_code=400, detail="Choose a valid routine task.")
    if tracking not in {"points", "streak"}:
        raise HTTPException(status_code=400, detail="Choose a valid tracking type.")

    state = connection.execute(
        "SELECT earned_points FROM gamification_state WHERE singleton = TRUE"
    ).fetchone()
    earned_points = state["earned_points"] if state else 0
    current = min(earned_points, body.target) if tracking == "points" else 0
    earned = tracking == "points" and current >= body.target
    row = connection.execute(
        """
        INSERT INTO achievements (
            id, title, description, category, tier, xp, target,
            tracking, task_id, reward, milestone_interval,
            current, unlocked_at, awarded_xp
        )
        VALUES (
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
            CASE WHEN %s THEN NOW() ELSE NULL END, %s
        )
        RETURNING *
        """,
        (
            str(uuid4()),
            body.title.strip(),
            body.description.strip(),
            body.category.strip(),
            body.tier.strip(),
            body.xp,
            body.target,
            tracking,
            task_id,
            (body.reward or "").strip(),
            body.target if tracking == "streak" else None,
            current,
            earned,
            body.xp if earned else 0,
        ),
    ).fetchone()
    connection.commit()
    return {
        "achievement": achievement_json(row),
        "earnedAchievements": [earned_achievement_summary(row)] if earned else [],
    }
