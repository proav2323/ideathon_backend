import logging
from pathlib import Path
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import firebase_admin
from firebase_admin import auth as fb_auth
from firebase_admin import credentials

from app.config import get_settings

logger = logging.getLogger("cropcycle.auth")
security = HTTPBearer(auto_error=False)

_firebase_initialized: bool = False


def init_firebase() -> bool:
    """Safely initialize Firebase Admin SDK if credentials exist."""
    global _firebase_initialized
    if _firebase_initialized or firebase_admin._apps:
        _firebase_initialized = True
        return True

    settings = get_settings()
    cred_path = settings.firebase_credentials_path
    if not cred_path or not Path(cred_path).exists():
        logger.warning(
            "Firebase credentials not found. Set FIREBASE_CREDENTIALS_PATH "
            "or enable DEV_AUTH_BYPASS=true for local development."
        )
        return False

    try:
        cred = credentials.Certificate(cred_path)
        firebase_admin.initialize_app(cred)
        _firebase_initialized = True
        logger.info("Firebase Admin initialized from %s", cred_path)
        return True
    except Exception as exc:
        logger.error("Failed to initialize Firebase Admin: %s", exc)
        return False


def verify_id_token(token: str) -> dict:
    """
    Verify a Firebase ID token, or accept a dev token when DEV_AUTH_BYPASS=true.

    Dev token format examples:
      - dev:+919876543210
      - dev:officer:+919876543299
      - dev:uid:<user_id>:<phone>
    """
    settings = get_settings()

    if settings.dev_auth_bypass and token.startswith("dev:"):
        parts = token.split(":")
        if len(parts) == 2:
            phone = parts[1]
            return {
                "uid": f"dev-{phone.replace('+', '')}",
                "phone_number": phone,
                "dev_bypass": True,
            }
        if len(parts) == 3:
            role_hint, phone = parts[1], parts[2]
            return {
                "uid": f"dev-{role_hint}-{phone.replace('+', '')}",
                "phone_number": phone,
                "role_hint": role_hint,
                "dev_bypass": True,
            }
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid dev token format. Use 'dev:+91XXXXXXXXXX'.",
        )

    if not init_firebase():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Firebase Auth is not configured on this server.",
        )

    try:
        return fb_auth.verify_id_token(token)
    except fb_auth.ExpiredIdTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Firebase ID token has expired.",
        )
    except fb_auth.InvalidIdTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Firebase ID token.",
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Authentication failed: {exc}",
        )


def get_token_claims(
    credentials_obj: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> dict:
    if not credentials_obj or not credentials_obj.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization Bearer token is required.",
        )
    return verify_id_token(credentials_obj.credentials)


def get_optional_token_claims(
    credentials_obj: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> Optional[dict]:
    if not credentials_obj or not credentials_obj.credentials:
        return None
    return verify_id_token(credentials_obj.credentials)
