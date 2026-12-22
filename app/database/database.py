from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase

# For local development with SQLite; swap for PostgreSQL/MySQL URL in production
SQLALCHEMY_DATABASE_URL = "postgresql://neondb_owner:npg_VX73gbSincGR@ep-broad-shadow-bnwmdbhe-pooler.c-10.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

class Base(DeclarativeBase):
    pass
