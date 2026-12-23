import datetime
import uuid
from firebase_admin import auth
from fastapi import Depends, HTTPException, status
from app.database.database_models import Farms, Users, Residues, Buyers
from app.models.body_data import add_farm_data, add_residue_data, create_buyer_data
from sqlalchemy.orm import Session
from app.database.database import engine

DbSession = Session(bind=engine)

def create_buyer(data: create_buyer_data):
    try:
        buyer = Buyers()
        buyer.id = uuid.uuid4()
        buyer.created_at = datetime.datetime.now()
        buyer.buyer_type = data.buyer_type
        buyer.latitude = data.lat
        buyer.longitude = data.long
        buyer.required_crop = data.required_crop
        buyer.required_quantity = data.required_quantity
        buyer.user_id = data.user_id

        DbSession.add(buyer)
        DbSession.commit()
        DbSession.refresh(buyer)

        return {"message": "buyer added"}
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"error occured: {str(e)}")

def find_buyers(crop_type: str):
    try:
        buyers = DbSession.query(Buyers).filter(Buyers.required_crop == crop_type)
        return buyers
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"error occurred: {str(e)}")