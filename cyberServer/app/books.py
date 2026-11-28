from fastapi import APIRouter, Depends, HTTPException, Query

from app.database import get_connection

router = APIRouter(prefix="/api/books", tags=["books"])


# List stable book records from the configured ebook and audiobook libraries.
# @param connection - The database connection supplied for this request.
# @returns Books sorted by title and path.
@router.get("")
def list_books(connection=Depends(get_connection)) -> list[dict[str, object]]:
    raise HTTPException(status_code=501, detail="Book listing is not implemented.")


# Read saved offline reference details for one book.
# @param path - The validated book path from the query.
# @param library - The selected library name.
# @param connection - The database connection supplied for this request.
# @returns Saved reference details.
@router.get("/details")
def get_book_details(
    path: str = Query(), library: str = Query(default="ebooks"), connection=Depends(get_connection)
) -> dict[str, object]:
    raise HTTPException(status_code=501, detail="Book details are not implemented.")


# Save validated reference details and optional cover data.
# @param body - The book path, details, library, and optional encoded cover.
# @param connection - The database connection supplied for this request.
# @returns The Node-compatible save response.
@router.post("/details")
def save_book_details(
    body: dict[str, object], connection=Depends(get_connection)
) -> dict[str, bool]:
    raise HTTPException(status_code=501, detail="Saving book details is not implemented.")


# Serve a validated saved cover with its stored MIME type.
# @param path - The validated book path from the query.
# @param library - The selected library name.
# @param connection - The database connection supplied for this request.
# @returns Cover bytes with no-store headers.
@router.get("/cover")
def get_book_cover(
    path: str = Query(), library: str = Query(default="ebooks"), connection=Depends(get_connection)
):
    raise HTTPException(status_code=501, detail="Book cover serving is not implemented.")
