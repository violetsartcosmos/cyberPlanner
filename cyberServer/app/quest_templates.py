from fastapi import APIRouter, Depends, HTTPException

from app.database import get_connection

router = APIRouter(prefix="/api/quest-templates", tags=["quest-templates"])


# List seeded quest templates in track and position order.
# @param connection - The database connection supplied for this request.
# @returns The available quest templates.
@router.get("")
def list_quest_templates(connection=Depends(get_connection)) -> list[dict[str, object]]:
    raise HTTPException(status_code=501, detail="Quest templates are not implemented.")


# List historically accepted template IDs.
# @param connection - The database connection supplied for this request.
# @returns The template ID collection expected by Node.
@router.get("/accepted")
def list_accepted_template_ids(connection=Depends(get_connection)) -> dict[str, list[str]]:
    raise HTTPException(status_code=501, detail="Accepted templates are not implemented.")


# Accept one template without allowing a duplicate historical acceptance.
# @param template_id - The quest template identifier from the URL.
# @param connection - The database connection supplied for this request.
# @returns The Node-compatible acceptance response.
@router.post("/{template_id}/accept", status_code=201)
def accept_quest_template(
    template_id: str, connection=Depends(get_connection)
) -> dict[str, bool]:
    raise HTTPException(status_code=501, detail="Template acceptance is not implemented.")
