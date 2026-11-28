from fastapi import APIRouter, Depends, HTTPException

from app.database import get_connection

router = APIRouter(prefix="/api", tags=["rewards"])


# List the server-defined reward catalogue.
# @returns Reward IDs, titles, and costs matching the Node catalogue.
@router.get("/rewards")
def list_rewards() -> list[dict[str, object]]:
    raise HTTPException(status_code=501, detail="Reward catalogue parity is not implemented.")


# Redeem a reward without allowing concurrent requests to overdraw points.
# @param reward_id - The reward identifier from the URL.
# @param connection - The database connection supplied for this request.
# @returns The reward ID and remaining balance.
@router.post("/rewards/{reward_id}/redemptions", status_code=201)
def redeem_reward(
    reward_id: str, connection=Depends(get_connection)
) -> dict[str, object]:
    raise HTTPException(status_code=501, detail="Reward redemption is not implemented.")
