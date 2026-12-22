import datetime
from firebase_admin import auth
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from app.database.database_models import Users
from app.models.body_data import register_user_data
from sqlalchemy.orm import Session
from app.database.database import engine

DbSession = Session(engine)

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

        user = DbSession.query(Users).filter(Users.phone_number == phone_number).first()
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

def sign_up(data: register_user_data):
    try:
         user = Users()
         user.name = data.name
         user.created_at = datetime.datetime.now()
         user.role = data.role
         user.language = data.language
         user.id = data.id_token
         user.phone = data.phone_number

         DbSession.add(user)

         return {"messeage": "user created successfully"}

    except Exception as e:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=f"Authentication failed: {str(e)}")