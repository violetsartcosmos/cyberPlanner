

import datetime
from app.point_ledger import award_points
import psycopg
from fastapi import APIRouter, Depends, Query, HTTPException
from pydantic import BaseModel, StrictBool
from app.achievements import (
    EarnedAchievement,
    advance_streak_achievements,
    unique_earned_achievements,
)
from app.tasks import parse_id
from app.database import get_connection
from app.tasks import WEEKDAYS

# Describe the requested routine kind.
class RoutineKindUpdate(BaseModel):
    kind: str


# Describe the requested completion state.
class RoutineCompletionUpdate(BaseModel):
    completed: StrictBool


router = APIRouter(prefix="/api/routines", tags=["routines"])


# List routine definitions and weekday groups.
# @param connection - The database connection supplied for this request.
# @returns An object with routines and routineGroups arrays.
#
# Each routine has id, list, weekday, title, kind, and points; weekday is
# null for an ungrouped routine. Each group has id, weekday, title, and
# message. Match the ordering and group selection in Node's loadRoutines.
@router.get("")
def list_routines(
    connection: psycopg.Connection = Depends(get_connection),
) -> dict[str, object]:
    routines = connection.execute("""
        SELECT
            routine.id,
            routine.list,
            routine.title,
            routine.kind,
            routine.points,
            (
                SELECT routine_group.weekday
                FROM routine_task_groups AS assignment
                JOIN routine_groups AS routine_group
                ON routine_group.id = assignment.group_id
                WHERE assignment.task_id = routine.id
                ORDER BY assignment.group_id
                LIMIT 1
            ) AS weekday
        FROM routine_tasks AS routine
        ORDER BY
            routine.list,
            weekday IS NOT NULL,
            CASE (
                SELECT routine_group.weekday
                FROM routine_task_groups AS assignment
                JOIN routine_groups AS routine_group
                ON routine_group.id = assignment.group_id
                WHERE assignment.task_id = routine.id
                ORDER BY assignment.group_id
                LIMIT 1
            )
                WHEN 'monday' THEN 0
                WHEN 'tuesday' THEN 1
                WHEN 'wednesday' THEN 2
                WHEN 'thursday' THEN 3
                WHEN 'friday' THEN 4
                WHEN 'saturday' THEN 5
                WHEN 'sunday' THEN 6
            END,
            routine.id
    """).fetchall()
    weekday_positions = {weekday: i for i, weekday in enumerate(WEEKDAYS)}
    groups = connection.execute("SELECT id, weekday, title, message FROM routine_groups ORDER BY weekday, id").fetchall()
    groups.sort(key=lambda group: weekday_positions[group["weekday"]])
    # Return the routines and routine groups as dictionaries.
    return {"routines": [dict(row) for row in routines], "routineGroups": [dict(row) for row in groups]}


# Change a routine's kind and its server-owned point value.
# @param routine_id - The positive integer routine ID from the URL.
# @param body - The requested kind: side, main, or boss.
# @param connection - The database connection supplied for this request.
# @returns The numeric id and kind; invalid IDs or kinds return 400, and
# missing routines return 404.
#
# Assign points from the kind (side: 10, main: 50, boss: 150), not from
# client input. Save both fields together and commit the update.
@router.patch("/{routine_id}")
def update_routine_kind(
    routine_id: str,
    body: RoutineKindUpdate,
    connection: psycopg.Connection = Depends(get_connection),
) -> dict[str, object]:
    kind_to_points = {"side": 10, "main": 50, "boss": 150}
    if body.kind not in kind_to_points:
        raise HTTPException(status_code=400, detail="That routine type is invalid")
    points = kind_to_points[body.kind]
    parsed_routine_id = parse_id(routine_id)
    if parsed_routine_id is None:
        raise HTTPException(status_code=400, detail="That routine is invalid")
    result = connection.execute(
        "UPDATE routine_tasks SET kind = %s, points = %s WHERE id = %s RETURNING id, kind",
        (body.kind, points, parsed_routine_id),
    ).fetchone()
    if not result:
        raise HTTPException(status_code=404, detail="That routine no longer exists")
    connection.commit()
    return {"id": result["id"], "kind": result["kind"]}


# List the checked routine IDs for a planner date.
# @param selected_date - The date query parameter in YYYY-MM-DD format.
# @param connection - The database connection supplied for this request.
# @returns The date and taskIds as strings ordered by numeric task ID.
#
# Node returns 400 for a missing or invalid date.
@router.get("/completions")
def get_routine_completions(
    selected_date: str | None = Query(default=None, alias="date"),
    connection: psycopg.Connection = Depends(get_connection),
) -> dict[str, object]:
    if selected_date:
        try:
            day = datetime.datetime.strptime(selected_date, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date format")
    else:
        raise HTTPException(status_code=400, detail="Missing date")
    if day.date().isoformat() != selected_date:
        raise HTTPException(status_code=400, detail="Invalid date format")
    result = connection.execute(
        "SELECT task_id FROM routine_task_completions WHERE day = %s ORDER BY task_id ASC",
        (selected_date,),
    ).fetchall()
    return {"date": selected_date, "taskIds": [str(row["task_id"]) for row in result]}


# Set a routine's completion state for a planner date.
# @param routine_id - The positive integer routine ID from the URL.
# @param selected_date - The planner date from the URL in YYYY-MM-DD format.
# @param body - The requested completed state.
# @param connection - The database connection supplied for this request.
# @returns The date, string taskId, completed state, checkedTaskIds, and
# earnedAchievements.
#
# Reject invalid IDs, dates, and completion states with 400; return 404 for
# a missing routine or one not assigned to that weekday. FastAPI's default
# body validation returns 422, so resolve that difference before parity.
# The check, one-time point award, and achievement counter update belong in one
# serializable transaction. Unchecking removes the check, not the award.
# Update only the achievements affected by this completion transition.
@router.put("/{routine_id}/completions/{selected_date}")
def set_routine_completion(
    routine_id: str,
    selected_date: str,
    body: RoutineCompletionUpdate,
    connection: psycopg.Connection = Depends(get_connection),
) -> dict[str, object]:
    parsed_routine_id = parse_id(routine_id)
    if parsed_routine_id is None:
        raise HTTPException(status_code=400, detail="Invalid routine ID")
    with connection.transaction():
        connection.execute(
        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
        )
        try:
            day = datetime.datetime.strptime(selected_date, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date format")
        if day.date().isoformat() != selected_date:
            raise HTTPException(status_code=400, detail="Invalid date format")
        routine = connection.execute(
            """
            SELECT points
            FROM routine_tasks AS routine
            WHERE routine.id = %s
            AND (
                NOT EXISTS (
                SELECT 1
                FROM routine_task_groups
                WHERE task_id = routine.id
                )
                OR EXISTS (
                SELECT 1
                FROM routine_task_groups AS assignment
                JOIN routine_groups AS routine_group
                    ON routine_group.id = assignment.group_id
                WHERE assignment.task_id = routine.id
                    AND routine_group.weekday = %s
                )
            )
            """,
            (parsed_routine_id, WEEKDAYS[day.weekday()],),
        ).fetchone()
        if routine is None:
            raise HTTPException(status_code=404, detail="Routine not found")
        earned_achievements: list[EarnedAchievement] = []
        if body.completed:
            completion = connection.execute(
                "INSERT INTO routine_task_completions (day, task_id) VALUES (%s, %s) "
                "ON CONFLICT (day, task_id) DO NOTHING RETURNING task_id",
                (day.date(), parsed_routine_id),
            ).fetchone()
            award = award_points(
                task_key=f"builtin:{selected_date}:{routine_id}",
                points=routine["points"],
                selected_date=day.date(),
                connection=connection,
            )
            earned_achievements.extend(award["earnedAchievements"])
        else:
            completion = connection.execute(
                "DELETE FROM routine_task_completions "
                "WHERE day = %s AND task_id = %s RETURNING task_id",
                (day.date(), parsed_routine_id),
            ).fetchone()

        checked_task_ids = [
            str(row["task_id"])
            for row in connection.execute(
                "SELECT task_id FROM routine_task_completions "
                "WHERE day = %s ORDER BY task_id",
                (day.date(),),
            ).fetchall()
        ]
        if completion:
            streak_task_ids: list[str | None] = [routine_id]
            if len(checked_task_ids) == int(body.completed):
                streak_task_ids.append(None)
            earned_achievements.extend(
                advance_streak_achievements(
                    connection,
                    day.date(),
                    body.completed,
                    streak_task_ids,
                )
            )
        return {
            "date": selected_date,
            "taskId": str(parsed_routine_id),
            "completed": body.completed,
            "checkedTaskIds": checked_task_ids,
            "earnedAchievements": unique_earned_achievements(earned_achievements),
        }
