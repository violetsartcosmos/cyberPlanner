from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response

router = APIRouter(prefix="/auth", tags=["auth"])


# Start Google sign-in and save the OAuth state in the response flow.
# @param request - The incoming request and cookies.
# @returns A redirect to Google's authorization endpoint.
@router.get("/google")
def start_google_auth(request: Request) -> Response:
    raise HTTPException(status_code=501, detail="Google sign-in is not implemented.")


# Complete Google sign-in after the provider redirects back.
# @param request - The callback request and cookies.
# @param code - The provider authorization code.
# @param state - The signed OAuth state value.
# @returns A redirect to the app or a controlled failure response.
@router.get("/callback")
def finish_google_auth(
    request: Request, code: str | None = None, state: str | None = None
) -> Response:
    raise HTTPException(status_code=501, detail="Google callback is not implemented.")


# Clear the signed session and return to the signed-out app.
# @param request - The logout request and cookies.
# @returns A redirect with the session cookie removed.
@router.get("/logout")
def logout(request: Request) -> Response:
    raise HTTPException(status_code=501, detail="Logout is not implemented.")
