from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, StrictInt, StrictStr

from app.database import get_connection


# Describe all fields required to create a quest.
class QuestInput(BaseModel):
    title: StrictStr
    description: StrictStr
    kind: StrictStr
    tier: StrictStr
    points: StrictInt


router = APIRouter(prefix="/api/quests", tags=["quests"])


# List active quests.
# @param connection - The database connection supplied for this request.
# @returns Non-deleted quests in Node's order.
@router.get("")
def list_quests(connection=Depends(get_connection)) -> list[dict[str, object]]:
    raise HTTPException(status_code=501, detail="Quest listing is not implemented.")


# Read one active quest.
# @param quest_id - The quest identifier from the URL.
# @param connection - The database connection supplied for this request.
# @returns The requested quest.
@router.get("/{quest_id}")
def get_quest(quest_id: str, connection=Depends(get_connection)) -> dict[str, object]:
    raise HTTPException(status_code=501, detail="Quest reading is not implemented.")


# Create a quest.
# @param body - The validated quest fields.
# @param connection - The database connection supplied for this request.
# @returns The created quest.
@router.post("", status_code=201)
def create_quest(body: QuestInput, connection=Depends(get_connection)) -> dict[str, object]:
    raise HTTPException(status_code=501, detail="Quest creation is not implemented.")


# Update only supplied quest fields.
# @param quest_id - The quest identifier from the URL.
# @param body - The partial quest update.
# @param connection - The database connection supplied for this request.
# @returns The updated quest.
@router.patch("/{quest_id}")
def update_quest(
    quest_id: str, body: dict[str, object], connection=Depends(get_connection)
) -> dict[str, object]:
    raise HTTPException(status_code=501, detail="Quest updating is not implemented.")


# Soft-delete a quest without removing its awards.
# @param quest_id - The quest identifier from the URL.
# @param connection - The database connection supplied for this request.
# @returns An empty HTTP 204 response.
@router.delete("/{quest_id}", status_code=204)
def delete_quest(quest_id: str, connection=Depends(get_connection)) -> Response:
    raise HTTPException(status_code=501, detail="Quest deletion is not implemented.")


# Complete a quest and award its original point value once.
# @param quest_id - The quest identifier from the URL.
# @param connection - The database connection supplied for this request.
# @returns The Node-compatible completion response.
@router.post("/{quest_id}/complete")
def complete_quest(quest_id: str, connection=Depends(get_connection)) -> dict[str, bool]:
    raise HTTPException(status_code=501, detail="Quest completion is not implemented.")
