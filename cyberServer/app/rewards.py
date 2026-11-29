from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, StrictInt, StrictStr, Field

from app.database import get_connection
from app.point_ledger import spend_points


# Describe the title and cost required to create a reward.
class RewardInput(BaseModel):
    title: StrictStr
    cost: StrictInt = Field(gt=0)


# Describe optional reward fields accepted by PATCH.
class RewardPatch(BaseModel):
    title: StrictStr | None = None
    cost: StrictInt | None = Field(default=None, gt=0)


router = APIRouter(prefix="/api", tags=["rewards"])


# Read one active reward from the catalogue.
# @param reward_id - The reward identifier from the URL.
# @param connection - The database connection supplied for this request.
# @returns The active reward.
def get_reward(reward_id: str, connection) -> dict[str, object]:
    reward = connection.execute(
        """
        SELECT id, title, cost
        FROM rewards
        WHERE id = %s AND deleted IS FALSE
        """,
        (reward_id,),
    ).fetchone()
    if reward is None:
        raise HTTPException(status_code=404, detail="That reward is not available.")
    return reward


# List the active reward catalogue from least to most expensive.
# @param connection - The database connection supplied for this request.
# @returns Reward IDs, titles, and costs.
@router.get("/rewards")
def list_rewards(connection=Depends(get_connection)) -> list[dict[str, object]]:
    return connection.execute(
        """
        SELECT id, title, cost
        FROM rewards
        WHERE deleted IS FALSE
        ORDER BY cost ASC, title ASC
        """
    ).fetchall()


# Read one active reward.
# @param reward_id - The reward identifier from the URL.
# @param connection - The database connection supplied for this request.
# @returns The requested reward.
@router.get("/rewards/{reward_id}")
def read_reward(
    reward_id: str, connection=Depends(get_connection)
) -> dict[str, object]:
    return get_reward(reward_id, connection)


# Create a reward in the active catalogue.
# @param body - The validated reward fields.
# @param connection - The database connection supplied for this request.
# @returns The created reward.
@router.post("/rewards", status_code=201)
def create_reward(
    body: RewardInput, connection=Depends(get_connection)
) -> dict[str, object]:
    title = body.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Reward title is required.")
    with connection.transaction():
        return connection.execute(
            """
            INSERT INTO rewards (id, title, cost)
            VALUES (%s, %s, %s)
            RETURNING id, title, cost
            """,
            (str(uuid4()), title, body.cost),
        ).fetchone()


# Rename or reprice an active reward.
# @param reward_id - The reward identifier from the URL.
# @param body - The supplied reward fields.
# @param connection - The database connection supplied for this request.
# @returns The updated reward.
@router.patch("/rewards/{reward_id}")
def update_reward(
    reward_id: str,
    body: RewardPatch,
    connection=Depends(get_connection),
) -> dict[str, object]:
    if body.title is None and body.cost is None:
        raise HTTPException(
            status_code=400, detail="Provide at least one reward field."
        )
    with connection.transaction():
        reward = get_reward(reward_id, connection)
        title = body.title.strip() if body.title is not None else reward["title"]
        if not title:
            raise HTTPException(
                status_code=400, detail="Reward title is required."
            )
        return connection.execute(
            """
            UPDATE rewards
            SET title = %s, cost = %s
            WHERE id = %s AND deleted IS FALSE
            RETURNING id, title, cost
            """,
            (title, body.cost if body.cost is not None else reward["cost"], reward_id),
        ).fetchone()


# Soft-delete an active reward without changing historical redemptions.
# @param reward_id - The reward identifier from the URL.
# @param connection - The database connection supplied for this request.
# @returns An empty HTTP 204 response.
@router.delete("/rewards/{reward_id}", status_code=204)
def delete_reward(
    reward_id: str, connection=Depends(get_connection)
) -> Response:
    with connection.transaction():
        deleted_reward = connection.execute(
            """
            UPDATE rewards
            SET deleted = TRUE
            WHERE id = %s AND deleted IS FALSE
            RETURNING id
            """,
            (reward_id,),
        ).fetchone()
        if deleted_reward is None:
            raise HTTPException(status_code=404, detail="That reward is not available.")
    return Response(status_code=204)


# Redeem an active reward without allowing concurrent requests to overdraw points.
# @param reward_id - The reward identifier from the URL.
# @param connection - The database connection supplied for this request.
# @returns The redeemed reward ID and resulting balance.
@router.post("/rewards/{reward_id}/redemptions", status_code=201)
def redeem_reward(
    reward_id: str, connection=Depends(get_connection)
) -> dict[str, object]:
    with connection.transaction():
        reward = get_reward(reward_id, connection)
    balance, redeemed = spend_points(
        reward["id"], reward["title"], reward["cost"], connection
    )
    if not redeemed:
        raise HTTPException(
            status_code=409,
            detail=(
                f"You need {reward['cost'] - balance} more points "
                f"for {reward['title']}."
            ),
        )
    return {"rewardId": reward["id"], "balance": balance}
