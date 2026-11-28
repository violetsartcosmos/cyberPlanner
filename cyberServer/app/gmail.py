from fastapi import APIRouter, Depends, HTTPException, Query

from app.database import get_connection

router = APIRouter(prefix="/api/google/gmail/messages", tags=["gmail"])


# Search Gmail and return message summaries without storing message bodies.
# @param query - The required non-empty Gmail search query.
# @returns Email summaries matching Node's response shape.
@router.get("")
def search_gmail(query: str = Query()) -> dict[str, list[dict[str, object]]]:
    raise HTTPException(status_code=501, detail="Gmail search is not implemented.")


# Import one Gmail message as an external planner task.
# @param message_id - The Gmail message ID from the URL.
# @param selected_date - The planner date from the URL.
# @param connection - The database connection supplied for this request.
# @returns A task import notification with 201 on creation or 200 when present.
@router.post("/{message_id}/tasks/{selected_date}")
def import_gmail_task(
    message_id: str, selected_date: str, connection=Depends(get_connection)
) -> dict[str, str]:
    raise HTTPException(status_code=501, detail="Gmail task import is not implemented.")
