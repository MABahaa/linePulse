from sqlalchemy import create_engine, Column, Integer, String, Float, ForeignKey, DateTime, UniqueConstraint
from sqlalchemy.orm import declarative_base, sessionmaker, relationship
from datetime import datetime
import secrets
import os

# Use absolute path to ensure consistent database location regardless of working directory
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE_PATH = os.path.join(BASE_DIR, "linepulse.db")
DATABASE_URL = f"sqlite:///{DATABASE_PATH}"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class User(Base):
    """Internal users for authentication."""
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=True)
    password_hash = Column(String, nullable=True)
    full_name = Column(String, nullable=False)
    role = Column(String, default="technician")  # admin, engineer, technician
    status = Column(String, default="pending")  # pending, approved, rejected
    created_at = Column(DateTime, default=datetime.utcnow)


class Session(Base):
    """User sessions for authentication."""
    __tablename__ = "sessions"
    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String, unique=True, index=True, nullable=False, default=lambda: secrets.token_urlsafe(32))
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", backref="sessions")


class Model(Base):
    __tablename__ = "models"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True)
    model_stations = relationship("ModelStation", back_populates="model", cascade="all, delete-orphan")
    stations = relationship("Station", secondary="model_stations", back_populates="models", viewonly=True)

class Station(Base):
    __tablename__ = "stations"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True)
    stage = Column(String, index=True)  # Assembly, Subline, Test, Packing
    resource_type = Column(String) # Manpower, Machine Jig
    resource_count = Column(Integer, default=1)
    devices_count = Column(Integer, default=1, nullable=True) # Only for Machine
    __table_args__ = (
        UniqueConstraint("name", "stage", name="uq_station_name_stage"),
    )
    station_models = relationship("ModelStation", back_populates="station", cascade="all, delete-orphan")
    models = relationship("Model", secondary="model_stations", back_populates="stations", viewonly=True)


class ModelStation(Base):
    __tablename__ = "model_stations"
    id = Column(Integer, primary_key=True, index=True)
    model_id = Column(Integer, ForeignKey("models.id"), nullable=False)
    station_id = Column(Integer, ForeignKey("stations.id"), nullable=False)
    sequence = Column(Integer, nullable=True)

    __table_args__ = (
        UniqueConstraint("model_id", "station_id", name="uq_model_station"),
    )

    model = relationship("Model", back_populates="model_stations")
    station = relationship("Station", back_populates="station_models")

class TimeStudyRecord(Base):
    __tablename__ = "time_study_records"
    id = Column(Integer, primary_key=True, index=True)
    model_id = Column(Integer, ForeignKey("models.id"))
    station_id = Column(Integer, ForeignKey("stations.id"))
    stage = Column(String)
    record_1 = Column(Float, nullable=True)
    record_2 = Column(Float, nullable=True)
    record_3 = Column(Float, nullable=True)
    record_4 = Column(Float, nullable=True)
    record_5 = Column(Float, nullable=True)
    avg_ct = Column(Float)
    final_ct = Column(Float)
    uph = Column(Float)
    is_stable = Column(Integer, default=1)  # 1 = stable, 0 = unstable
    comment = Column(String, nullable=True)
    timestamp = Column(DateTime, default=datetime.utcnow)

class KPIHistory(Base):
    __tablename__ = "kpi_history"
    id = Column(Integer, primary_key=True, index=True)
    model_id = Column(Integer, ForeignKey("models.id"))
    stage = Column(String)
    stage_uph = Column(Float)
    manpower = Column(Integer)
    upph = Column(Float)
    timestamp = Column(DateTime, default=datetime.utcnow)


Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
