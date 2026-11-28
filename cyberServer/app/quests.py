from datetime import date
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, StrictInt, StrictStr

from app.database import get_connection
from app.point_ledger import award_points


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
    return connection.execute(
        "SELECT * FROM quests WHERE deleted IS FALSE ORDER BY created_at DESC"
    ).fetchall()


# Read one active quest.
# @param quest_id - The quest identifier from the URL.
# @param connection - The database connection supplied for this request.
# @returns The requested quest.
@router.get("/{quest_id}")
def get_quest(quest_id: str, connection=Depends(get_connection)) -> dict[str, object]:
    quest = connection.execute(
        "SELECT * FROM quests WHERE id = %s AND deleted IS FALSE",
        (quest_id,),
    ).fetchone()
    if not quest: raise HTTPException(status_code=404, detail="That quest no longer exists.")
    return quest


# Create a quest.
# @param body - The validated quest fields.
# @param connection - The database connection supplied for this request.
# @returns The created quest.
@router.post("", status_code=201)
def create_quest(body: QuestInput, connection=Depends(get_connection)) -> dict[str, object]:
    with connection.transaction():
        return connection.execute(
            """
            INSERT INTO quests (id, title, description, kind, tier, points)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                str(uuid4()),
                body.title.strip(),
                body.description.strip(),
                body.kind.strip(),
                body.tier.strip(),
                body.points,
            ),
        ).fetchone()


# Update only supplied quest fields.
# @param quest_id - The quest identifier from the URL.
# @param body - The partial quest update.
# @param connection - The database connection supplied for this request.
# @returns The updated quest.
@router.patch("/{quest_id}")
def update_quest(
    quest_id: str, body: dict[str, object], connection=Depends(get_connection)
) -> dict[str, object]:
    with connection.transaction():
        quest = connection.execute(
            "SELECT * FROM quests WHERE id = %s AND deleted IS FALSE",
            (quest_id,),
        ).fetchone()
        if quest is None: raise HTTPException(status_code=404, detail="That quest no longer exists.")
        if not any(
            field in body
            for field in ("title", "description", "kind", "tier", "points")
        ): raise HTTPException(status_code=400, detail="Provide at least one quest field.")

        return connection.execute(
            """
            UPDATE quests
            SET title = %s,
                description = %s,
                kind = %s,
                tier = %s,
                points = %s
            WHERE id = %s AND deleted IS FALSE
            RETURNING *
            """,
            (
                body["title"].strip() if "title" in body else quest["title"],
                body["description"].strip() if "description" in body else quest["description"],
                body["kind"].strip() if "kind" in body else quest["kind"],
                body["tier"].strip() if "tier" in body else quest["tier"],
                body["points"] if "points" in body else quest["points"],
                quest_id,
            ),
        ).fetchone()


# Soft-delete a quest without removing its awards.
# @param quest_id - The quest identifier from the URL.
# @param connection - The database connection supplied for this request.
# @returns An empty HTTP 204 response.
@router.delete("/{quest_id}", status_code=204)
def delete_quest(quest_id: str, connection=Depends(get_connection)) -> Response:
    with connection.transaction():
        deleted_quest = connection.execute(
            """
            UPDATE quests
            SET deleted = TRUE
            WHERE id = %s AND deleted IS FALSE
            RETURNING id
            """,
            (quest_id,),
        ).fetchone()
        if deleted_quest is None: raise HTTPException(status_code=404, detail="That quest no longer exists.")
    return Response(status_code=204)


# Complete a quest and award its original point value once.
# @param quest_id - The quest identifier from the URL.
# @param connection - The database connection supplied for this request.
# @returns The Node-compatible completion response.
@router.post("/{quest_id}/complete")
def complete_quest(quest_id: str, connection=Depends(get_connection)) -> dict[str, bool]:
    with connection.transaction():
        connection.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        quest = connection.execute(
            """
            SELECT points, deleted, completed_at
            FROM quests
            WHERE id = %s
            """,
            (quest_id,),
        ).fetchone()
        if quest is None or quest["deleted"]: raise HTTPException(status_code=404, detail="That quest no longer exists.")
        if quest["completed_at"] is not None: raise HTTPException(status_code=409, detail="That quest is already complete.")

        connection.execute(
            "UPDATE quests SET completed_at = NOW() WHERE id = %s",
            (quest_id,),
        )
        award_points(
            task_key=f"quest:{quest_id}",
            points=quest["points"],
            selected_date=date.today(),
            connection=connection,
        )
        return {"ok": True}
