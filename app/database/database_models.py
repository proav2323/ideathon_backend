import datetime as dt
from typing import List
from typing import Optional
from sqlalchemy import ForeignKey
from sqlalchemy import String, DateTime, Date, JSON, Text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.orm import Mapped
from sqlalchemy.orm import mapped_column
from sqlalchemy.orm import relationship
from sqlalchemy.ext.mutable import MutableList
from app.database.database import Base

class Users(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(Text, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(Text, index=True)
    phone: Mapped[str] = mapped_column(Text, unique=True)
    role: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(Text)
    created_at: Mapped[dt.date] = mapped_column(Date)

    farms: Mapped[List["Farms"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    buyers: Mapped[List["Buyers"]] = relationship(back_populates="user", cascade="all, delete-orphan")

class Farms(Base):
    __tablename__ = "farms"

    id: Mapped[str] = mapped_column(Text, primary_key=True, index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    crop_stage: Mapped[str] = mapped_column(Text)
    crop_type: Mapped[str] = mapped_column(Text)
    area: Mapped[float] = mapped_column()
    longitude: Mapped[float] = mapped_column()
    latitude: Mapped[float] = mapped_column()

    user: Mapped["Users"] = relationship(back_populates="farms")
    diagnoses: Mapped[List["Diagnosis"]] = relationship(back_populates="farm", cascade="all, delete-orphan")
    residues: Mapped[List["Residues"]] = relationship(back_populates="farm", cascade="all, delete-orphan")

class Diagnosis(Base):
    __tablename__ = "diagnosis"

    id: Mapped[str] = mapped_column(Text, primary_key=True, index=True)
    farm_id: Mapped[str] = mapped_column(ForeignKey("farms.id"))
    image_url: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(Text)
    created_at: Mapped[dt.date] = mapped_column(Date)
    updated_at: Mapped[dt.date] = mapped_column()
    confidence: Mapped[float] = mapped_column()
    diseases: Mapped[list[str]] = mapped_column(MutableList.as_mutable(ARRAY(String)), default=list)

    farm: Mapped["Farms"] = relationship(back_populates="diagnosis")

class Residues(Base):
    __tablename__ = "residues"

    id: Mapped[str] = mapped_column(Text, primary_key=True, index=True)
    farm_id: Mapped[str] = mapped_column(ForeignKey("farms.id"))
    crop_type: Mapped[str] = mapped_column(Text)
    quantity_kg: Mapped[float] = mapped_column()
    health_status: Mapped[str] = mapped_column(Text)
    created_at: Mapped[dt.date] = mapped_column(Date)
    allowed_outlets = mapped_column(JSON)
    availability_date: Mapped[dt.date] = mapped_column(Date)

    farm: Mapped["Farms"] = relationship(back_populates="residues")

class Buyers(Base):
    __tablename__ = "buyers"

    id: Mapped[str] = mapped_column(Text, primary_key=True, index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    buyer_type: Mapped[str] = mapped_column(Text)
    required_crop: Mapped[str] = mapped_column(Text)
    created_at: Mapped[dt.date] = mapped_column(Date)
    required_quantity: Mapped[float] = mapped_column()
    longitude: Mapped[float] = mapped_column()
    latitude: Mapped[float] = mapped_column()

    user: Mapped["Users"] = relationship(back_populates="buyers")



