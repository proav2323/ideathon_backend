import datetime
import uuid
from firebase_admin import auth
from fastapi import Depends, HTTPException, status
from app.database.database_models import Farms, Users
from app.models.body_data import add_farm_data
from sqlalchemy.orm import Session
from app.database.database import engine

DbSession = Session(engine)

def create_farms(data: add_farm_data):
    try:
        farm = Farms()
        farm.area = data.area
        farm.crop_stage = data.crop_stage
        farm.crop_type = data.crop_type
        farm.diagnoses = []
        farm.id = str(uuid.uuid4())
        farm.latitude = data.lat
        farm.longitude = data.long
        farm.user_id = data.user_id
        farm.residues = []
        
        DbSession.add(farm)
        DbSession.commit()
        DbSession.refresh(farm)

        return {"message": "farm added"}
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"error occured: {str(e)}")

def get_user_farms(data: str):
    try:
        decoded_token = auth.verify_id_token(data)
        phone_number = decoded_token.get("phone_number")

        if not phone_number:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="phone number not found")
        
        user = DbSession.query(Users).filter(Users.phone == phone_number).first()

        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="user not found")
        
        farms = DbSession.query(Farms).filter(Farms.user_id == user.id)

        return farms
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"error occured: {str(e)}")

def get_user_farms_id(id: str):
    try:
        farms = DbSession.query(Farms).filter(Farms.id == id).first()

        if not farms:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="farm")

        return farms
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"error occured: {str(e)}")