from fastapi import APIRouter, Depends, HTTPException, Query

from app.database import get_connection

router = APIRouter(prefix="/api/books/bookmarks", tags=["bookmarks"])


# List bookmarks for a validated book.
# @param path - The book path from the query.
# @param library - The selected library name.
# @param connection - The database connection supplied for this request.
# @returns Bookmarks in their stored order.
@router.get("")
def list_bookmarks(
    path: str = Query(), library: str = Query(default="ebooks"), connection=Depends(get_connection)
) -> list[dict[str, object]]:
    raise HTTPException(status_code=501, detail="Bookmark listing is not implemented.")


# Add a bookmark to a stable book record.
# @param body - The path, position, label, and optional library.
# @param connection - The database connection supplied for this request.
# @returns The saved bookmark.
@router.post("")
def create_bookmark(
    body: dict[str, object], connection=Depends(get_connection)
) -> dict[str, object]:
    raise HTTPException(status_code=501, detail="Bookmark creation is not implemented.")


# Delete a bookmark by its query-string ID.
# @param path - The book path from the query.
# @param bookmark_id - The bookmark ID from the id query parameter.
# @param library - The selected library name.
# @param connection - The database connection supplied for this request.
# @returns The Node-compatible delete response.
@router.delete("")
def delete_bookmark(
    path: str = Query(),
    bookmark_id: str = Query(alias="id"),
    library: str = Query(default="ebooks"),
    connection=Depends(get_connection),
) -> dict[str, bool]:
    raise HTTPException(status_code=501, detail="Bookmark deletion is not implemented.")
