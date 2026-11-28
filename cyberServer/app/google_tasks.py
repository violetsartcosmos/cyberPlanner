from fastapi import APIRouter, Depends, HTTPException

from app.database import get_connection

router = APIRouter(prefix="/api/google/tasks", tags=["google-tasks"])


# Synchronize all eligible Google task lists with planner persistence.
# @param selected_date - The planner date used for the synchronization request.
# @param connection - The database connection supplied for this request.
# @returns The checked-record count and notification message.
@router.post("/sync/{selected_date}")
def sync_google_tasks(
    selected_date: str, connection=Depends(get_connection)
) -> dict[str, object]:
    raise HTTPException(status_code=501, detail="Google Tasks sync is not implemented.")
