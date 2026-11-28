import datetime
import re
from datetime import date

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, StrictBool

from app.achievements import advance_point_achievements
from app.database import get_connection


# Describe the requested exercise completion state.
class TherapyCompletionUpdate(BaseModel):
    completed: StrictBool


router = APIRouter(prefix="/api/therapy", tags=["therapy"])


# Convert a YYYY-MM-DD value to a date accepted by the Node API.
# @param value - The planner date from the query string.
# @returns The matching calendar date.
def parse_therapy_date(value: str | None) -> date:
    if (
        not value
        or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)
        or int(value[:4]) < 100
    ):
        raise HTTPException(status_code=400, detail="That planner date is invalid.")
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise HTTPException(
            status_code=400, detail="That planner date is invalid."
        ) from error


# Read therapy sessions, exercise completion states, and earned points.
# @param selected_date - The date query parameter in YYYY-MM-DD format.
# @param connection - The database connection supplied for this request.
# @returns An object with therapySessions and earnedPoints.
#
# Each session contains id, label, title, and exercises. Each exercise contains
# id, name, prescription, instructions, purpose, assignment points, and
# completed. Order sessions and exercises by their stored positions.
# Count earned points for this date's "pt:" ledger awards, even if an exercise
# was later unchecked. Read the plan, completions, and points consistently.
# Node returns 400 for a missing or invalid date.
@router.get("/sessions")
def get_therapy_sessions(
    selected_date: str | None = Query(default=None, alias="date"),
    connection: psycopg.Connection = Depends(get_connection),
) -> dict[str, object]:
    day = parse_therapy_date(selected_date)
    with connection.transaction():
        connection.execute(
            "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
        )
        therapy_sessions = connection.execute(
            """
            SELECT
                therapy_session.id,
                therapy_session.label,
                therapy_session.title,
                COALESCE((
                    SELECT json_agg(
                        json_build_object(
                            'id', therapy_exercise.id,
                            'name', therapy_exercise.name,
                            'prescription', therapy_exercise.prescription,
                            'instructions', therapy_exercise.instructions,
                            'purpose', therapy_exercise.purpose,
                            'points', assignment.points,
                            'completed', completion.id IS NOT NULL
                        )
                        ORDER BY assignment.position
                    )
                    FROM therapy_session_exercises AS assignment
                    JOIN therapy_exercises AS therapy_exercise
                        ON therapy_exercise.id = assignment.exercise_id
                    LEFT JOIN therapy_completions AS completion
                        ON completion.session_id = assignment.session_id
                        AND completion.exercise_id = assignment.exercise_id
                        AND completion.day = %s
                    WHERE assignment.session_id = therapy_session.id
                ), '[]'::json) AS exercises
            FROM therapy_sessions AS therapy_session
            ORDER BY therapy_session.position
            """,
            (day,),
        ).fetchall()
        earned_points = connection.execute(
            """
            SELECT COALESCE(SUM(amount), 0) AS amount
            FROM point_ledger
            WHERE entry_type = 'earn'
                AND task_date = %s
                AND task_key LIKE %s
            """,
            (day, f"pt:{selected_date}:%"),
        ).fetchone()
    return {
        "therapySessions": [dict(row) for row in therapy_sessions],
        "earnedPoints": earned_points["amount"] if earned_points else 0,
    }


# Set an exercise's completion state for a therapy session and date.
# @param session_id - The therapy session ID from the URL.
# @param exercise_id - The exercise ID from the URL.
# @param selected_date - The planner date from the URL in YYYY-MM-DD format.
# @param body - The requested completed state.
# @param connection - The database connection supplied for this request.
# @returns The date, sessionId, exerciseId, completed, and earnedAchievements.
#
# Check that the exercise is assigned to the session before saving. Completing
# creates a row in therapy_completions and awards points only once using the
# key pt:{date}:{session_id}:{exercise_id}; unchecking deletes the completion
# row but retains the award. Advance point achievements only when a new award
# is inserted. Keep the completion, award, and achievement update in one
# serializable transaction.
# Node returns 400 for invalid input and 404 for a missing assignment.
# FastAPI's default body validation returns 422; resolve that before parity.
@router.put("/sessions/{session_id}/exercises/{exercise_id}/completions/{selected_date}")
def set_therapy_completion(
    session_id: str,
    exercise_id: str,
    selected_date: str,
    body: TherapyCompletionUpdate,
    connection: psycopg.Connection = Depends(get_connection),
) -> dict[str, object]:
    if not selected_date or selected_date.strip() == "":
        raise HTTPException(status_code=400, detail="Missing date")
    try:
        day = datetime.datetime.strptime(selected_date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail="Incorrect date format")
    if day.date().isoformat() != selected_date:
        raise HTTPException(status_code=400, detail="Invalid date format")
    therapy_session_exercise = connection.execute(
        "SELECT * FROM therapy_session_exercises WHERE session_id = %s AND exercise_id = %s",
        (session_id, exercise_id)
    ).fetchone()
    if not therapy_session_exercise:
        raise HTTPException(status_code=404, detail="Exercise not assigned to session")
    if not body.completed:
        connection.execute(
            "DELETE FROM therapy_completions WHERE day = %s AND session_id = %s AND exercise_id = %s",
            (day.date(), session_id, exercise_id)
        )
    else:
        connection.execute(
            "INSERT INTO therapy_completions (day, session_id, exercise_id) VALUES (%s, %s, %s) ON CONFLICT (day, session_id, exercise_id) DO NOTHING",
            (day.date(), session_id, exercise_id)
        )
        award = connection.execute(
            """
            INSERT INTO point_ledger (amount, entry_type, task_key, task_date)
            VALUES (%s, 'earn', %s, %s)
            ON CONFLICT DO NOTHING RETURNING id
            """,
            (
                therapy_session_exercise["points"],
                f"pt:{selected_date}:{session_id}:{exercise_id}",
                day.date(),
            ),
        ).fetchone()
        earned_achievements = (
            advance_point_achievements(connection, therapy_session_exercise["points"])
            if award is not None
            else []
        )
    connection.commit()
    return {
        "date": selected_date,
        "sessionId": session_id,
        "exerciseId": exercise_id,
        "completed": body.completed,
        "earnedAchievements": [] if not body.completed else earned_achievements
    }

