import datetime as dt
from typing import Any, List, Optional

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, JSON, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.database import Base


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


class Users(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(Text, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(Text, index=True)
    phone: Mapped[str] = mapped_column(Text, unique=True, index=True)
    role: Mapped[str] = mapped_column(Text, default="farmer")  # farmer | buyer | officer
    language: Mapped[str] = mapped_column(Text, default="en")  # en | hi | pa | do
    village: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow)

    farms: Mapped[List["Farms"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    buyers: Mapped[List["Buyers"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Farms(Base):
    __tablename__ = "farms"

    id: Mapped[str] = mapped_column(Text, primary_key=True, index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    village: Mapped[Optional[str]] = mapped_column(Text, nullable=True, index=True)
    crop_stage: Mapped[str] = mapped_column(Text, default="vegetative")
    crop_type: Mapped[str] = mapped_column(Text, index=True)
    area: Mapped[float] = mapped_column(Float)  # in acres
    longitude: Mapped[float] = mapped_column(Float)
    latitude: Mapped[float] = mapped_column(Float)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow)

    user: Mapped["Users"] = relationship(back_populates="farms")
    diagnosis: Mapped[List["Diagnosis"]] = relationship(back_populates="farm", cascade="all, delete-orphan")
    residues: Mapped[List["Residues"]] = relationship(back_populates="farm", cascade="all, delete-orphan")


class Diagnosis(Base):
    __tablename__ = "diagnosis"

    id: Mapped[str] = mapped_column(Text, primary_key=True, index=True)
    farm_id: Mapped[Optional[str]] = mapped_column(ForeignKey("farms.id", ondelete="SET NULL"), nullable=True, index=True)
    user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    image_url: Mapped[str] = mapped_column(Text)
    crop_type: Mapped[Optional[str]] = mapped_column(Text, nullable=True, index=True)
    diagnosis_type: Mapped[str] = mapped_column(Text, default="disease", index=True)  # healthy | disease | invasive
    issue_name: Mapped[str] = mapped_column(Text, default="Unknown")
    diseases: Mapped[list[str]] = mapped_column(JSON, default=list)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    severity: Mapped[str] = mapped_column(Text, default="low", index=True)  # none | low | medium | high | critical
    health_status: Mapped[str] = mapped_column(Text, default="contaminated", index=True)  # clean | contaminated
    is_invasive: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    allowed_outlets: Mapped[list[str]] = mapped_column(JSON, default=list)
    blocked_outlets: Mapped[list[str]] = mapped_column(JSON, default=list)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # {en, hi, pa, do}
    treatment_steps: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # {en: [...], hi: [...], ...}
    residue_advice: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # {en, hi, pa, do}
    latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True, index=True)
    longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True, index=True)
    village: Mapped[Optional[str]] = mapped_column(Text, nullable=True, index=True)
    ai_provider: Mapped[str] = mapped_column(Text, default="gemini")  # gemini | demo_fallback
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow, index=True)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)

    farm: Mapped[Optional["Farms"]] = relationship(back_populates="diagnosis")


class Residues(Base):
    __tablename__ = "residues"

    id: Mapped[str] = mapped_column(Text, primary_key=True, index=True)
    farm_id: Mapped[str] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    diagnosis_id: Mapped[Optional[str]] = mapped_column(ForeignKey("diagnosis.id", ondelete="SET NULL"), nullable=True)
    crop_type: Mapped[str] = mapped_column(Text, index=True)
    quantity_kg: Mapped[float] = mapped_column(Float)
    health_status: Mapped[str] = mapped_column(Text, index=True)  # clean | contaminated
    allowed_outlets: Mapped[list[str]] = mapped_column(JSON, default=list)
    blocked_outlets: Mapped[list[str]] = mapped_column(JSON, default=list)
    estimated_price_per_kg: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(Text, default="available", index=True)  # available | matched | collected
    availability_date: Mapped[dt.date] = mapped_column(Date)
    latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    village: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow)

    farm: Mapped["Farms"] = relationship(back_populates="residues")
    matches: Mapped[List["ResidueMatches"]] = relationship(back_populates="residue", cascade="all, delete-orphan")


class Buyers(Base):
    __tablename__ = "buyers"

    id: Mapped[str] = mapped_column(Text, primary_key=True, index=True)
    user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(Text, index=True)
    phone: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    buyer_type: Mapped[str] = mapped_column(Text, index=True)
    # clean-only: cattle_feed | paper_mill | packaging | mushroom_substrate
    # accepts contaminated: compost | biogas | biomass_power
    required_crop: Mapped[str] = mapped_column(Text, index=True)  # crop name or "any"
    required_quantity_kg: Mapped[float] = mapped_column(Float, default=0.0)
    price_per_kg: Mapped[float] = mapped_column(Float, default=0.0)
    accepts_contaminated: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    longitude: Mapped[float] = mapped_column(Float)
    latitude: Mapped[float] = mapped_column(Float)
    verified: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow)

    user: Mapped[Optional["Users"]] = relationship(back_populates="buyers")
    matches: Mapped[List["ResidueMatches"]] = relationship(back_populates="buyer", cascade="all, delete-orphan")


class ResidueMatches(Base):
    __tablename__ = "residue_matches"

    id: Mapped[str] = mapped_column(Text, primary_key=True, index=True)
    residue_id: Mapped[str] = mapped_column(ForeignKey("residues.id", ondelete="CASCADE"), index=True)
    buyer_id: Mapped[str] = mapped_column(ForeignKey("buyers.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(Text, default="requested", index=True)  # requested | accepted | rejected | collected
    distance_km: Mapped[float] = mapped_column(Float, default=0.0)
    offered_price_per_kg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow)

    residue: Mapped["Residues"] = relationship(back_populates="matches")
    buyer: Mapped["Buyers"] = relationship(back_populates="matches")


class Advisories(Base):
    __tablename__ = "advisories"

    id: Mapped[str] = mapped_column(Text, primary_key=True, index=True)
    officer_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(Text)
    issue_name: Mapped[str] = mapped_column(Text, index=True)
    crop_type: Mapped[str] = mapped_column(Text, index=True)
    severity: Mapped[str] = mapped_column(Text, default="medium")  # low | medium | high | critical
    village: Mapped[str] = mapped_column(Text, index=True)
    radius_km: Mapped[float] = mapped_column(Float, default=10.0)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    message: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # {en, hi, pa, do}
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow, index=True)
