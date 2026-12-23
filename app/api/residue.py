import datetime
import uuid
from firebase_admin import auth
from fastapi import Depends, HTTPException, status
from app.database.database_models import Farms, Users, Residues
from app.models.body_data import add_farm_data, add_residue_data
from sqlalchemy.orm import Session
from app.database.database import engine

DbSession = Session(bind=engine)

def create_residue(data: add_residue_data):
    try:
        residue = Residues()
        residue.allowed_outlets = data.allowed_outlets
        residue.availability_date = data.availibillity_date
        residue.created_at = datetime.datetime.now()
        residue.crop_type = data.crop_type
        residue.farm_id = data.farm_id
        residue.health_status = data.health_status
        residue.quantity_kg = data.quantity_kg
        residue.id = uuid.uuid4()

        DbSession.add(residue)
        DbSession.commit()
        DbSession.refresh(residue)

        return {"message": "residue added"}
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"error occured: {str(e)}")

def get_available_residues():
    try:
        residues = DbSession.query(Residues).filter(Residues.availability_date >= datetime.datetime.now())
        return residues
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"error occured: {str(e)}")