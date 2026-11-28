from fastapi import APIRouter, Depends, HTTPException, Query

from app.database import get_connection

router = APIRouter(prefix="/api/planner", tags=["planner"])


# Compose the selected-date dashboard and calendar resource.
# @param selected_date - The planner date from the query parameter.
# @param connection - The database connection supplied for this request.
# @returns Profile, external-task, point, and calendar-planner data.
@router.get("/calendar")
def get_planner_calendar(
    selected_date: str = Query(alias="date"), connection=Depends(get_connection)
) -> dict[str, object]:
    raise HTTPException(status_code=501, detail="Planner calendar parity is not implemented.")
