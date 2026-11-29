import time
from datetime import date, datetime, timezone

import psycopg
from fastapi import APIRouter, Depends, Query

from app.achievements import advance_point_achievements
from app.database import get_connection

router = APIRouter(prefix="/api", tags=["points"])


# Format a PostgreSQL timestamp as a UTC ISO string with milliseconds.
# @param value - The database timestamp.
# @returns The Node-compatible timestamp.
def _iso_timestamp(value: datetime) -> str:
    return (
        value.astimezone(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


# Award points once for a stable task key.
# @param task_key - The globally unique earn key for the task occurrence.
# @param points - The server-owned number of points to award.
# @param selected_date - The planner date to which the award is attributed.
# @param connection - The database connection supplied by the calling operation.
# @returns Whether the award was inserted and any earned achievements.
def award_points(
    task_key: str,
    points: int,
    selected_date: date,
    connection: psycopg.Connection,
) -> dict[str, object]:
    earned_achievements: list[dict[str, object]] = []
    award = connection.execute(
        "INSERT INTO point_ledger (amount, entry_type, task_key, task_date) "
        "VALUES (%s, 'earn', %s, %s) "
        "ON CONFLICT DO NOTHING RETURNING id",
        (points, task_key, selected_date),
    ).fetchone()
    if award:
        earned_achievements.extend(
            advance_point_achievements(connection, points)
        )
    return {"awarded": award is not None, "earnedAchievements": earned_achievements}


# Spend points only when the current balance covers an already-validated reward.
# @param reward_id - The reward ID stored in the ledger.
# @param reward_name - The reward name stored as a redemption snapshot.
# @param cost - The positive number of points to spend.
# @param connection - The database connection supplied for this request.
# @returns The resulting balance and whether the reward was redeemed.
def spend_points(
    reward_id: str,
    reward_name: str,
    cost: int,
    connection: psycopg.Connection,
) -> tuple[int, bool]:
    for attempt in range(6):
        try:
            with connection.transaction():
                connection.execute(
                    "SET TRANSACTION ISOLATION LEVEL SERIALIZABLE"
                )
                row = connection.execute(
                    "SELECT COALESCE(SUM(amount), 0) AS balance FROM point_ledger"
                ).fetchone()
                balance = row["balance"]
                if balance < cost:
                    return balance, False
                connection.execute(
                    """
                    INSERT INTO point_ledger
                        (amount, entry_type, reward_id, reward_name)
                    VALUES (%s, 'spend', %s, %s)
                    """,
                    (-cost, reward_id, reward_name),
                )
                return balance - cost, True
        except psycopg.errors.SerializationFailure:
            if attempt == 5:
                raise
            time.sleep(0.01 * (2**attempt))

    raise RuntimeError("Reward redemption retry loop ended unexpectedly.")


# Read balance and date-scoped point information in one consistent snapshot.
# @param selected_date - The planner date from the date query parameter.
# @param connection - The database connection supplied for this request.
# @returns The Node-compatible point summary.
@router.get("/points")
def get_all_points(
    selected_date: date = Query(alias="date"),
    connection: psycopg.Connection = Depends(get_connection),
) -> dict[str, object]:
    with connection.transaction():
        connection.execute(
            "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
        )
        balance_row = connection.execute(
            "SELECT COALESCE(SUM(amount), 0) AS balance FROM point_ledger"
        ).fetchone()
        today_row = connection.execute(
            """
            SELECT COALESCE(SUM(amount), 0) AS points
            FROM point_ledger
            WHERE entry_type = 'earn' AND task_date = %s
            """,
            (selected_date,),
        ).fetchone()
        earned_rows = connection.execute(
            "SELECT task_key FROM point_ledger WHERE entry_type = 'earn'"
        ).fetchall()
        redemption_rows = connection.execute(
            """
            SELECT reward_id, reward_name, amount, created_at
            FROM point_ledger
            WHERE entry_type = 'spend'
            ORDER BY created_at DESC
            LIMIT 10
            """
        ).fetchall()

    return {
        "balance": balance_row["balance"],
        "todayPoints": today_row["points"],
        "earnedTaskKeys": [row["task_key"] for row in earned_rows],
        "redemptions": [
            {
                "rewardId": row["reward_id"],
                "rewardName": row["reward_name"],
                "amount": -row["amount"],
                "createdAt": _iso_timestamp(row["created_at"]),
            }
            for row in redemption_rows
        ],
    }
