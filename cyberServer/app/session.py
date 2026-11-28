from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.database import get_connection

router = APIRouter(prefix="/api/session", tags=["session"])


# Load configuration state or the authenticated app shell.
# @param request - The incoming request, including cookies and authError.
# @param selected_date - The optional selected date; invalid values fall back to today.
# @param connection - The database connection supplied for this request.
# @returns The Node-compatible session shell response.
@router.get("")
def get_session(
    request: Request,
    selected_date: str | None = Query(default=None, alias="date"),
    connection=Depends(get_connection),
) -> dict[str, object]:
    raise HTTPException(status_code=501, detail="Session shell parity is not implemented.")
