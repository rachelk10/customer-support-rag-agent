import os

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from google.auth.transport import requests
from google.oauth2 import id_token

bearer = HTTPBearer(auto_error=False)


def require_staff(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> str:
    if creds is None:
        raise HTTPException(401, "Missing token")
    client_id = os.environ["GOOGLE_CLIENT_ID"]
    try:
        claims = id_token.verify_oauth2_token(
            creds.credentials, requests.Request(), client_id
        )
    except Exception:
        raise HTTPException(401, "Invalid token")

    staff = {e.strip().lower() for e in os.getenv("STAFF_EMAILS", "").split(",") if e.strip()}
    email = claims.get("email", "").lower()
    if not claims.get("email_verified") or email not in staff:
        raise HTTPException(403, "Not allowed")
    return email
