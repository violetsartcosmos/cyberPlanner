from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, StrictBool, StrictStr

from app.database import get_connection


# Describe a completion update for a synced external task.
class ExternalTaskCompletion(BaseModel):
    date: StrictStr
    completed: StrictBool


router = APIRouter(prefix="/api/external-tasks", tags=["external-tasks"])


# List active Google and Gmail tasks visible on a planner date.
# @param selected_date - The planner date from the query parameter.
# @param connection - The database connection supplied for this request.
# @returns The visible synced tasks.
@router.get("")
def list_external_tasks(
    selected_date: str = Query(alias="date"), connection=Depends(get_connection)
) -> list[dict[str, object]]:
    raise HTTPException(status_code=501, detail="External task listing is not implemented.")


# Update a synced task remotely and then persist the local completion.
# @param source - The source name, google or gmail.
# @param task_id - The provider task identifier from the URL.
# @param body - The planner date and requested completion state.
# @param connection - The database connection supplied for this request.
# @returns The saved source, ID, date, and completion state.
@router.put("/{source}/{task_id}/completion")
def set_external_task_completion(
    source: str,
    task_id: str,
    body: ExternalTaskCompletion,
    connection=Depends(get_connection),
) -> dict[str, object]:
    raise HTTPException(status_code=501, detail="External task updates are not implemented.")
