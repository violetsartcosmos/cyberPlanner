from fastapi import APIRouter, Depends, HTTPException, Header, Query

from app.database import get_connection

router = APIRouter(prefix="/api/books", tags=["book-files"])


# Stream a validated ebook or audiobook, including a supported byte range.
# @param path - The book path from the query.
# @param library - The selected library name.
# @param byte_range - The optional HTTP Range header.
# @returns A full or partial file response.
@router.get("/file")
def get_book_file(
    path: str = Query(),
    library: str = Query(default="ebooks"),
    byte_range: str | None = Header(default=None, alias="Range"),
):
    raise HTTPException(status_code=501, detail="Book file serving is not implemented.")


# Extract chapter metadata from a validated fixture or library book.
# @param path - The book path from the query.
# @param library - The selected library name.
# @returns The extracted chapter list.
@router.get("/chapters")
def get_book_chapters(
    path: str = Query(), library: str = Query(default="ebooks")
) -> list[dict[str, object]]:
    raise HTTPException(status_code=501, detail="Book chapter extraction is not implemented.")


# Rename a local book while preserving its stable database record.
# @param body - The path, new title, and optional library.
# @param connection - The database connection supplied for this request.
# @returns The updated book metadata.
@router.post("/rename")
def rename_book(
    body: dict[str, object], connection=Depends(get_connection)
) -> dict[str, object]:
    raise HTTPException(status_code=501, detail="Book rename is not implemented.")
