from firebase_admin import auth
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from app.database.database_models import Users
from app.database.database import SessionLocal as DbSession

def verify_phone_user(token: str) -> dict:
    try:
        # Verify the ID token against Firebase Auth
        decoded_token = auth.verify_id_token(token)

        # Ensure the user signed in with a phone number
        phone_number = decoded_token.get("phone_number")
        if not phone_number:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Token does not belong to a phone-authenticated user."
            )

        user = DbSession.query(Users).filter(User.phone_number == phone_number).first()
        result = decoded_token

        if not user:
            result['signed_in'] = False
            return result

        result['signed_in'] = True
        return result

    except auth.ExpiredIdTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Firebase ID token has expired."
        )
    except auth.InvalidIdTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Firebase ID token."
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Authentication failed: {str(e)}"
        )
