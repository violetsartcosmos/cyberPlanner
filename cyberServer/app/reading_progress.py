from fastapi import APIRouter, Depends, HTTPException, Query

from app.database import get_connection

router = APIRouter(prefix="/api/books/progress", tags=["book-progress"])


# Load a book's current reading or listening position.
# @param path - The book path from the query.
# @param library - The selected library name.
# @param connection - The database connection supplied for this request.
# @returns The stored position and revision.
@router.get("")
def get_book_progress(
    path: str = Query(), library: str = Query(default="ebooks"), connection=Depends(get_connection)
) -> dict[str, object]:
    raise HTTPException(status_code=501, detail="Book progress reading is not implemented.")


# Save a position while enforcing revision conflicts.
# @param body - The path, position, expected revision, and optional library.
# @param connection - The database connection supplied for this request.
# @returns The saved state, or the current state with conflict status.
@router.put("")
def save_book_progress(
    body: dict[str, object], connection=Depends(get_connection)
) -> dict[str, object]:
    raise HTTPException(status_code=501, detail="Book progress saving is not implemented.")
