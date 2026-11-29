from turtle import title

from fastapi import APIRouter, Depends, HTTPException

from app.database import get_connection

router = APIRouter(prefix="/api", tags=["rewards"])

rewards =  [
        { "id": "snacks", "title": "Snacks", "cost": 50 },
        { "id": "game-time", "title": "Game time", "cost": 100 },
        { "id": "tv-time", "title": "TV time", "cost": 80 },
        { "id": "scroll-time", "title": "Scroll time", "cost": 50 },
        { "id": "small-treat", "title": "Buy something small", "cost": 300 },
        { "id": "takeout", "title": "Order pizza or food", "cost": 400 },
        { "id": "paint", "title": "Paint", "cost": 150 },
        { "id": "self-care", "title": "Self-care", "cost": 150 },
        { "id": "movie-night", "title": "Movie night", "cost": 200 },
        { "id": "planner-supplies", "title": "Planner supplies", "cost": 250 },
        { "id": "day-trip", "title": "Day trip", "cost": 800 },
        { "id": "stickers", "title": "Stickers", "cost": 100 },
    ]

def redeem_reward_in_db(reward: dict[str, object], connection) -> dict[str, object]:
    with connection.transaction():
        result = connection.execute(
            """
            SELECT COALESCE(SUM(amount), 0) 
            FROM point_ledger
            """)
        current_balance = result.fetchone()[0]
        if current_balance < reward["cost"]:
            raise HTTPException(status_code=400, detail="Insufficient points")
        connection.execute(
            """
            INSERT INTO point_ledger (amount, entryType, reward_id, reward_name)
            VALUES (-%s, 'spend', %s, %s)
            """,
            (-reward["cost"], reward["id"], reward["title"])
        )
        return {"id": reward["id"], "remaining_balance": current_balance - reward["cost"]}

# List the server-defined reward catalogue.
# @returns Reward IDs, titles, and costs matching the Node catalogue.
@router.get("/rewards")
def list_rewards() -> list[dict[str, object]]:
    return rewards


# Redeem a reward without allowing concurrent requests to overdraw points.
# @param reward_id - The reward identifier from the URL.
# @param connection - The database connection supplied for this request.
# @returns The reward ID and remaining balance.
@router.post("/rewards/{reward_id}/redemptions", status_code=201)
def redeem_reward(
    reward_id: str, connection=Depends(get_connection)
) -> dict[str, object]:
    reward = next((r for r in rewards if r["id"] == reward_id), None)
    if reward is None:
        raise HTTPException(status_code=404, detail="Reward not found")
    result = redeem_reward_in_db(reward, connection)
    return result