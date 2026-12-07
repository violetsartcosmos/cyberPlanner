import base64
import os
import secrets
from functools import cache
from typing import NamedTuple
from urllib.parse import quote

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.id_token import verify_oauth2_token
from google_auth_oauthlib.flow import Flow
import psycopg

from app.database import get_connection
from app.google_connection import read_google_connection, save_google_connection

router = APIRouter(prefix="/auth", tags=["auth"])

GOOGLE_SCOPES = (
    "openid",
    "email",
    "https://www.googleapis.com/auth/tasks",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
)


class AuthConfiguration(NamedTuple):
    client_id: str
    client_secret: str
    redirect_uri: str
    allowed_email: str
    token_encryption_key: bytes


# Load and normalize Google authentication configuration once.
# @returns Shared authentication values for the process.
@cache
def get_auth_configuration() -> AuthConfiguration:
    return AuthConfiguration(
        client_id=os.environ["GOOGLE_CLIENT_ID"],
        client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
        redirect_uri=os.environ["GOOGLE_REDIRECT_URI"],
        allowed_email=os.environ["GOOGLE_ALLOWED_EMAIL"].lower(),
        token_encryption_key=base64.b64decode(
            os.environ["GOOGLE_TOKEN_ENCRYPTION_KEY"], validate=True
        ),
    )


# Build a configured Google OAuth web flow using the official Google package.
# @returns The OAuth flow for CyberPlanner's registered redirect URI.
def create_oauth_flow() -> Flow:
    configuration = get_auth_configuration()
    return Flow.from_client_config(
        {
            "web": {
                "client_id": configuration.client_id,
                "client_secret": configuration.client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": [configuration.redirect_uri],
            }
        },
        scopes=list(GOOGLE_SCOPES),
        redirect_uri=configuration.redirect_uri,
    )


# Encrypt a Google refresh token in the same base64 format as the Node backend.
# @param refresh_token - The provider refresh token to persist.
# @returns Base64 IV, authentication tag, and ciphertext joined by periods.
def encrypt_refresh_token(refresh_token: str) -> str:
    nonce = secrets.token_bytes(12)
    encrypted = AESGCM(
        get_auth_configuration().token_encryption_key
    ).encrypt(nonce, refresh_token.encode(), None)
    return ".".join(
        (
            base64.b64encode(nonce).decode(),
            base64.b64encode(encrypted[-16:]).decode(),
            base64.b64encode(encrypted[:-16]).decode(),
        )
    )


# Decrypt a refresh token previously stored by either backend.
# @param value - The base64 IV.tag.ciphertext value from PostgreSQL.
# @returns The original Google refresh token.
def decrypt_refresh_token(value: str) -> str:
    nonce, tag, ciphertext = (
        base64.b64decode(part, validate=True) for part in value.split(".")
    )
    return AESGCM(get_auth_configuration().token_encryption_key).decrypt(
        nonce, ciphertext + tag, None
    ).decode()


# Redirect a failed OAuth callback to the app with a short, visible message.
# @param message - The controlled authentication failure.
# @returns A redirect that preserves the app's auth error behavior.
def auth_error_redirect(message: str) -> RedirectResponse:
    return RedirectResponse(url=f"/?authError={quote(message[:240])}", status_code=302)


# Start Google sign-in and save the OAuth state in the signed session.
# @param request - The incoming request and signed session.
# @returns A redirect to Google's authorization endpoint.
@router.get("/google")
def start_google_auth(request: Request) -> RedirectResponse:
    configuration = get_auth_configuration()
    state = secrets.token_hex(32)
    request.session["oauthState"] = state
    return RedirectResponse(
        url=create_oauth_flow().authorization_url(
            access_type="offline",
            include_granted_scopes="true",
            prompt="consent",
            state=state,
            login_hint=configuration.allowed_email,
            hd=configuration.allowed_email.split("@", 1)[1],
        )[0],
        status_code=302,
    )


# Complete Google sign-in after the provider redirects back.
# @param request - The callback request and signed session.
# @param connection - The database connection for the encrypted refresh token.
# @returns A redirect to the signed-in app or a controlled failure.
@router.get("/callback")
def finish_google_auth(
    request: Request,
    connection: psycopg.Connection = Depends(get_connection),
) -> RedirectResponse:
    if request.query_params.get("state") != request.session.pop("oauthState", None):
        return auth_error_redirect("Google authorization state validation failed.")

    configuration = get_auth_configuration()
    flow = create_oauth_flow()
    flow.fetch_token(code=request.query_params["code"])
    email = verify_oauth2_token(
        flow.credentials.id_token,
        GoogleRequest(),
        configuration.client_id,
    )["email"].lower()
    if email != configuration.allowed_email:
        request.session.clear()
        return auth_error_redirect(
            "This Google account is not allowed to use CyberPlanner."
        )

    refresh_token = flow.credentials.refresh_token
    if not refresh_token:
        existing = read_google_connection(connection)
        if existing and str(existing["email"]).lower() == email:
            refresh_token = decrypt_refresh_token(
                str(existing["encrypted_refresh_token"])
            )
    save_google_connection(
        {
            "email": email,
            "encryptedRefreshToken": encrypt_refresh_token(refresh_token),
        },
        connection,
    )
    request.session["email"] = email
    return RedirectResponse(url="/", status_code=302)


# Clear the signed session and return to the signed-out app.
# @param request - The request containing the signed session.
# @returns A redirect whose response expires the session cookie.
@router.post("/logout")
def logout(request: Request) -> RedirectResponse:
    request.session.clear()
    return RedirectResponse(url="/", status_code=303)
