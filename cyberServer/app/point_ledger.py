from fastapi import APIRouter, Depends, HTTPException, Query

from app.database import get_connection

router = APIRouter(prefix="/api", tags=["points"])


# Award points once for a stable task key.
# @param task_key - The globally unique earn key for the task occurrence.
# @param points - The server-owned number of points to award.
# @param selected_date - The planner date to which the award is attributed.
# @param connection - The database connection supplied by the calling operation.
# @returns Whether this operation inserted a new award.
def award_points(
    task_key: str, points: int, selected_date: str, connection
) -> bool:
    raise HTTPException(status_code=501, detail="Point award parity is not implemented.")


# Read balance and date-scoped point information in one consistent snapshot.
# @param selected_date - The planner date from the date query parameter.
# @param connection - The database connection supplied for this request.
# @returns The Node-compatible point summary.
@router.get("/points")
def get_points(
    selected_date: str = Query(alias="date"),
    connection=Depends(get_connection),
) -> dict[str, object]:
    raise HTTPException(status_code=501, detail="Point summary parity is not implemented.")
