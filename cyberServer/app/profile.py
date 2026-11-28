from fastapi import APIRouter, Depends, HTTPException

from app.database import get_connection

router = APIRouter(prefix="/api/profile", tags=["profile"])


# Load the profile resource owned by the profile page.
# @param connection - The database connection supplied for this request.
# @returns Routine history, groups, achievements, lifetime XP, and newly earned items.
@router.get("")
def get_profile(connection=Depends(get_connection)) -> dict[str, object]:
    raise HTTPException(status_code=501, detail="Profile parity is not implemented.")
