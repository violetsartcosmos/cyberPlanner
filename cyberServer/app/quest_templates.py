from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException

from app.database import get_connection

router = APIRouter(prefix="/api/quest-templates", tags=["quest-templates"])


# List seeded quest templates in track and position order.
# @param connection - The database connection supplied for this request.
# @returns The available quest templates.
@router.get("")
def list_quest_templates(connection=Depends(get_connection)) -> list[dict[str, object]]:
    return connection.execute(
        """
        SELECT *
        FROM quest_templates
        ORDER BY track ASC, position ASC
        """
    ).fetchall()


# List historically accepted template IDs.
# @param connection - The database connection supplied for this request.
# @returns The template ID collection expected by Node.
@router.get("/accepted")
def list_accepted_template_ids(connection=Depends(get_connection)) -> dict[str, list[str]]:
    accepted_quests = connection.execute(
        """
        SELECT template_id
        FROM quests
        WHERE template_id IS NOT NULL
        """
    ).fetchall()
    return {"templateIds": [quest["template_id"] for quest in accepted_quests]}


# Accept one template without allowing a duplicate historical acceptance.
# @param template_id - The quest template identifier from the URL.
# @param connection - The database connection supplied for this request.
# @returns The Node-compatible acceptance response.
@router.post("/{template_id}/accept", status_code=201)
def accept_quest_template(
    template_id: str, connection=Depends(get_connection)
) -> dict[str, bool]:
    with connection.transaction():
        template = connection.execute(
            """
            SELECT *
            FROM quest_templates
            WHERE id = %s
            """,
            (template_id,),
        ).fetchone()
        if template is None: raise HTTPException(status_code=404, detail="That quest template no longer exists.")

        existing = connection.execute(
            """
            SELECT id
            FROM quests
            WHERE template_id = %s
            """,
            (template_id,),
        ).fetchone()
        if existing is not None: raise HTTPException(status_code=409, detail="That quest is already in your quest list.")

        connection.execute(
            """
            INSERT INTO quests
                (id, template_id, title, description, kind, tier, points)
            VALUES
                (%s, %s, %s, %s, %s, %s, %s)
            """,
            (str(uuid4()), template_id, template["title"], template["description"], template["kind"], template["tier"], template["points"]),
        )
    return {"ok": True}
