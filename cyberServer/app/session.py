import os
from datetime import date, datetime

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.database import get_connection

router = APIRouter(prefix="/api/session", tags=["session"])

REQUIRED_ENVIRONMENT = (
    "DATABASE_URL",
    "SESSION_SECRET",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "GOOGLE_REDIRECT_URI",
    "GOOGLE_ALLOWED_EMAIL",
    "GOOGLE_TOKEN_ENCRYPTION_KEY",
)


# List configuration that must exist before Google sign-in can work.
# @returns Environment variable names that are missing or empty.
def get_missing_configuration() -> list[str]:
    return [name for name in REQUIRED_ENVIRONMENT if not os.getenv(name)]


# Read and validate the configured account from the signed Starlette session.
# @param request - The incoming request containing the session cookie.
# @returns The signed-in email, or None for an invalid or signed-out session.
def get_signed_in_email(request: Request) -> str | None:
    email = request.session.get("email")
    allowed_email = os.getenv("GOOGLE_ALLOWED_EMAIL")
    if email is None or not allowed_email:
        return None
    return email if email.casefold() == allowed_email.casefold() else None


# Protect a FastAPI route with the configured CyberPlanner account.
# @param request - The incoming request containing the session cookie.
# @returns The authenticated email.
def require_sign_in(request: Request) -> str:
    email = get_signed_in_email(request)
    if email is None:
        raise HTTPException(
            status_code=401,
            detail="Sign in with your configured Google account first.",
        )
    return email


# Load configuration state or the authenticated app shell.
# @param request - The incoming request, including cookies and authError.
# @param selected_date - The optional selected date; invalid values fall back to today.
# @param connection - The database connection supplied for this request.
# @returns The Node-compatible session shell response.
@router.get("")
def get_session(
    request: Request,
    selected_date: str | None = Query(default=None, alias="date"),
    connection: psycopg.Connection = Depends(get_connection),
) -> dict[str, object]:
    missing_configuration = get_missing_configuration()
    auth_error = request.query_params.get("authError", "")[:240]
    if missing_configuration:
        return {
            "authenticated": False,
            "missingConfiguration": missing_configuration,
            "authError": auth_error,
        }

    email = get_signed_in_email(request)
    if email is None:
        return {
            "authenticated": False,
            "missingConfiguration": [],
            "authError": auth_error,
        }

    today = date.today()
    try:
        requested_date = date.fromisoformat(selected_date) if selected_date else today
    except ValueError:
        requested_date = today
    if requested_date.isoformat() != selected_date:
        requested_date = today

    row = connection.execute(
        """
        SELECT
          COALESCE((SELECT SUM(amount) FROM point_ledger), 0) AS balance,
          COALESCE((
            SELECT SUM(amount)
            FROM point_ledger
            WHERE entry_type = 'earn'
          ), 0) AS task_xp,
          COALESCE((
            SELECT SUM(awarded_xp)
            FROM achievements
          ), 0) AS achievement_xp
        """
    ).fetchone()
    return {
        "authenticated": True,
        "email": email,
        "today": today.isoformat(),
        "selected": requested_date.isoformat(),
        "balance": row["balance"],
        "totalXp": row["task_xp"] + row["achievement_xp"],
    }
