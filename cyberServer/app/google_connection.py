import psycopg


# Read the single stored Google connection without exposing token values.
# @param connection - The database connection supplied by the caller.
# @returns The connection data needed by Google integration services.
def read_google_connection(
    connection: psycopg.Connection,
) -> dict[str, object] | None:
    return connection.execute(
        """
        SELECT email, encrypted_refresh_token
        FROM google_connections
        WHERE singleton = TRUE
        """
    ).fetchone()


# Store the single Google connection using Node's encryption format.
# @param values - The validated connection values to persist.
# @param connection - The database connection supplied by the caller.
# @returns The stored connection metadata that is safe to expose internally.
def save_google_connection(
    values: dict[str, object], connection: psycopg.Connection
) -> None:
    connection.execute(
        """
        INSERT INTO google_connections (
            singleton, email, encrypted_refresh_token, updated_at
        )
        VALUES (TRUE, %s, %s, NOW())
        ON CONFLICT (singleton)
        DO UPDATE SET
            email = EXCLUDED.email,
            encrypted_refresh_token = EXCLUDED.encrypted_refresh_token,
            updated_at = NOW()
        """,
        (values["email"], values["encryptedRefreshToken"]),
    )
    connection.commit()
