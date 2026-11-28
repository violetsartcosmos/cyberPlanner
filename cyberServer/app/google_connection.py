from fastapi import HTTPException


# Read the single stored Google connection without exposing token values.
# @param connection - The database connection supplied by the caller.
# @returns The connection data needed by Google integration services.
def read_google_connection(connection) -> dict[str, object]:
    raise HTTPException(status_code=501, detail="Google connection reads are not implemented.")


# Store the single Google connection using Node's encryption format.
# @param values - The validated connection values to persist.
# @param connection - The database connection supplied by the caller.
# @returns The stored connection metadata that is safe to expose internally.
def save_google_connection(
    values: dict[str, object], connection
) -> dict[str, object]:
    raise HTTPException(status_code=501, detail="Google connection saves are not implemented.")
