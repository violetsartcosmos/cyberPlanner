import logging

import psycopg
from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse

from app.achievements import achievement_json
from app.database import get_connection
from app.routines import list_routines
from app.session import require_sign_in

router = APIRouter(prefix="/api/profile", tags=["profile"])
logger = logging.getLogger(__name__)


# Load the profile resource owned by the profile page.
# @param response - The HTTP response receiving cache controls.
# @param connection - The database connection supplied for this request.
# @returns Completion history, routine definitions, achievements, and lifetime XP.
@router.get("", response_model=None)
def get_profile(
    response: Response,
    connection: psycopg.Connection = Depends(get_connection),
    _email: str = Depends(require_sign_in),
) -> dict[str, object] | JSONResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        with connection.transaction():
            connection.execute(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
            )
            completion_summary = connection.execute(
                """
                SELECT COALESCE(
                    jsonb_object_agg(day, task_ids ORDER BY day),
                    '{}'::jsonb
                ) AS checks
                FROM (
                    SELECT
                        day::text AS day,
                        jsonb_agg(task_id::text ORDER BY task_id) AS task_ids
                    FROM routine_task_completions
                    GROUP BY day
                ) AS completion_days
                """
            ).fetchone()
            achievements = connection.execute(
                "SELECT * FROM achievements "
                "WHERE deleted = FALSE ORDER BY created_at ASC"
            ).fetchall()
            xp = connection.execute(
                """
                SELECT
                    COALESCE((
                        SELECT SUM(amount)
                        FROM point_ledger
                        WHERE entry_type = 'earn'
                    ), 0) AS task_xp,
                    COALESCE((
                        SELECT SUM(awarded_xp)
                        FROM achievements
                    ), 0) AS achievement_xp
                """
            ).fetchone()
            routines = list_routines(connection)
            return {
                "checks": completion_summary["checks"],
                "routines": routines["routines"],
                "routineGroups": routines["routineGroups"],
                "achievements": [achievement_json(row) for row in achievements],
                "totalXp": xp["task_xp"] + xp["achievement_xp"],
            }
    except Exception:
        logger.exception("Could not load profile.")
        return JSONResponse(
            status_code=500,
            content={"error": "Could not load profile."},
            headers={"Cache-Control": "no-store"},
        )
