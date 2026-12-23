import datetime
import uuid
from firebase_admin import auth
from fastapi import Depends, HTTPException, status
from app.database.database_models import Diagnosis
from app.models.body_data import add_farm_data
from sqlalchemy.orm import Session
from app.database.database import engine
from fastapi import FastAPI, File, UploadFile, Request
import os
import shutil

DbSession = Session(engine)

async def upload_photo(UPLOAD_DIR: str, request: Request, file: UploadFile = File(...)):
  try:
    file_extension = os.path.splitext(file.filename)[1]
    unique_filename = f"{uuid.uuid4()}{file_extension}"
    file_path = os.path.join(UPLOAD_DIR, unique_filename)

    # 4. Save the file to the server's hardware
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    base_url = str(request.base_url).rstrip("/")
    public_url = f"{base_url}/uploads/{unique_filename}"

    return {
        "filename": unique_filename,
        "url": public_url
    }
  except Exception as e:
     raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"error occured: {e}")

def get_diagnosis_by_id(id: str):
   try:
      diagnosis = DbSession.query(Diagnosis).filter(Diagnosis.id == id).first()

      if not diagnosis:
         raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"diagnosis result not found")

      return diagnosis
   except Exception as e:
      raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"error occured: {str(e)}")

def get_farm_diagnosis_history(farm_id: str):
   try:
      diagnosis = DbSession.query(Diagnosis).filter(Diagnosis.farm_id == farm_id)

      if not diagnosis:
         raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"diagnosis result not found")

      return diagnosis
   except Exception as e:
      raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"error occured: {str(e)}")