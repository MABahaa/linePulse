from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, status, Cookie
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from typing import List, Optional
from pydantic import BaseModel, field_validator, model_validator
from enum import Enum
from database import get_db, SessionLocal, Model, Station, ModelStation, TimeStudyRecord, KPIHistory, User, Session as UserSession
from auth import hash_password, verify_password, generate_random_password, generate_username, create_session, get_user_from_session, delete_session
import uvicorn
import pandas as pd
from io import BytesIO
from datetime import datetime
import statistics
import os
import logging
from dotenv import load_dotenv

load_dotenv()


logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Startup: Bootstrap initial admin
# ---------------------------------------------------------------------------
def create_initial_admin():
    """Create the initial admin from environment variables when needed."""
    db = SessionLocal()
    try:
        admin = db.query(User).filter(
            User.role == "admin",
            User.status == "approved"
        ).first()
        if admin:
            return

        admin_username = os.getenv("ADMIN_USERNAME")
        admin_password = os.getenv("ADMIN_PASSWORD")
        env = os.getenv("ENV", "development")

        if not admin_username or not admin_password:
            if env == "production":
                raise RuntimeError(
                    "No approved admin found. Set ADMIN_USERNAME and ADMIN_PASSWORD to bootstrap the system."
                )
            logger.warning(
                "Skipping admin bootstrap because ADMIN_USERNAME and/or ADMIN_PASSWORD are not set."
            )
            return

        username = admin_username.strip().lower()
        password = admin_password.strip()

        if not username:
            raise ValueError("ADMIN_USERNAME must not be empty")
        if not password:
            raise ValueError("ADMIN_PASSWORD must not be empty")
        if len(password) < 8:
            raise ValueError("ADMIN_PASSWORD must be at least 8 characters long")

        admin = db.query(User).filter(
            User.role == "admin",
            User.status == "approved"
        ).first()
        if admin:
            return

        admin = User(
            username=username,
            password_hash=hash_password(password),
            full_name="Administrator",
            role="admin",
            status="approved"
        )
        db.add(admin)
        db.commit()
        logger.info("Created initial admin user '%s' from environment bootstrap.", username)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_initial_admin()
    yield


app = FastAPI(title="LinePulse API", lifespan=lifespan)

# ---------------------------------------------------------------------------
# CORS Configuration (for development)
# In production, React is served from same origin via /api proxy
# ---------------------------------------------------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:8501", "http://127.0.0.1:8501"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Role-based access control
# ---------------------------------------------------------------------------
class UserRole(str, Enum):
    admin = "admin"
    engineer = "engineer"
    technician = "technician"


def get_current_user(
    db: Session = Depends(get_db),
    session_id: Optional[str] = Cookie(None)
) -> User:
    """Dependency to get current user from session cookie."""
    if not session_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated. Please login."
        )
    user = get_user_from_session(session_id, db)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session. Please login again."
        )
    return user


def require_role(allowed_roles: List[UserRole]):
    """Dependency that enforces role-based access control."""
    async def dependency(
        user: User = Depends(get_current_user)
    ) -> User:
        if user.status != "approved":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User account not approved yet."
            )
        if UserRole(user.role) not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied. Required role: {[r.value for r in allowed_roles]}"
            )
        return user
    return dependency


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
ALLOWANCE_FACTOR = 1.05
SECONDS_PER_HOUR = 3600
MAX_RECORDS = 5


# ---------------------------------------------------------------------------
# Enums — single source of truth for valid stage / resource values
# ---------------------------------------------------------------------------
class StageEnum(str, Enum):
    assembly = "Assembly"
    subline = "Subline"
    test = "Test"
    packing = "Packing"


class ResourceTypeEnum(str, Enum):
    manpower = "Manpower"
    machine_jig = "Machine Jig"


# ---------------------------------------------------------------------------
# Auth schemas
# ---------------------------------------------------------------------------
class UserRegistration(BaseModel):
    username: str
    password: str
    full_name: str
    role: UserRole

    @field_validator("username")
    @classmethod
    def username_must_not_be_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Username must not be blank")
        if len(v.strip()) < 3:
            raise ValueError("Username must be at least 3 characters")
        return v.strip().lower()

    @field_validator("password")
    @classmethod
    def password_must_be_valid(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Password must not be blank")
        if len(v) < 6:
            raise ValueError("Password must be at least 6 characters")
        return v

    @field_validator("full_name")
    @classmethod
    def full_name_must_not_be_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Full name must not be blank")
        return v.strip()

    @field_validator("role")
    @classmethod
    def role_must_not_be_admin(cls, v: UserRole) -> UserRole:
        if v == UserRole.admin:
            raise ValueError("Cannot register as admin")
        return v


class LoginRequest(BaseModel):
    username: str
    password: str

    @field_validator("username", "password")
    @classmethod
    def must_not_be_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Field must not be blank")
        return v.strip()


class ChangePassword(BaseModel):
    current_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def new_password_min_length(cls, v: str) -> str:
        if len(v) < 6:
            raise ValueError("Password must be at least 6 characters")
        return v


class ApprovalRequest(BaseModel):
    action: str  # "approve" or "reject"

    @field_validator("action")
    @classmethod
    def action_must_be_valid(cls, v: str) -> str:
        if v not in ("approve", "reject"):
            raise ValueError("Action must be 'approve' or 'reject'")
        return v


# ---------------------------------------------------------------------------
# User response schemas
# ---------------------------------------------------------------------------
class UserResponse(BaseModel):
    id: int
    username: Optional[str]
    full_name: str
    role: str
    status: str

    model_config = {"from_attributes": True}


class LoginResponse(BaseModel):
    message: str
    user: UserResponse


class ApprovalResponse(BaseModel):
    message: str
    user: UserResponse
    credentials: Optional[dict] = None  # Only for approval


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------
class ModelCreate(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Model name must not be blank")
        return v.strip()


class StationCreate(BaseModel):
    name: str
    stage: StageEnum
    resource_type: ResourceTypeEnum
    resource_count: int = 1
    devices_count: int = 1
    model_id: Optional[int] = None
    sequence: Optional[int] = None

    @field_validator("resource_count", "devices_count")
    @classmethod
    def counts_must_be_positive(cls, v: int) -> int:
        if v < 1:
            raise ValueError("Count must be at least 1")
        return v

    @field_validator("sequence")
    @classmethod
    def sequence_must_be_positive(cls, v: Optional[int]) -> Optional[int]:
        if v is None:
            return v
        if v < 1:
            raise ValueError("Sequence must be at least 1")
        return v


class TimeStudyCreate(BaseModel):
    model_id: int
    station_id: int
    stage: StageEnum
    records: List[float]
    comment: Optional[str] = None

    @field_validator("records")
    @classmethod
    def validate_records(cls, v: List[float]) -> List[float]:
        if not v:
            raise ValueError("At least one record is required")
        if len(v) > MAX_RECORDS:
            raise ValueError(f"Maximum {MAX_RECORDS} records allowed")
        if any(r <= 0 for r in v):
            raise ValueError("All record values must be greater than zero")
        return v


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------
class ModelResponse(BaseModel):
    id: int
    name: str

    model_config = {"from_attributes": True}


class StationResponse(BaseModel):
    id: int
    name: str
    stage: str
    resource_type: str
    resource_count: int
    devices_count: Optional[int]

    model_config = {"from_attributes": True}


class ModelStationCreate(BaseModel):
    station_id: int
    sequence: Optional[int] = None

    @field_validator("sequence")
    @classmethod
    def sequence_must_be_positive(cls, v: Optional[int]) -> Optional[int]:
        if v is None:
            return v
        if v < 1:
            raise ValueError("Sequence must be at least 1")
        return v


class ModelStationResponse(BaseModel):
    model_id: int
    station_id: int
    sequence: Optional[int]
    station: StationResponse

    model_config = {"from_attributes": True}


class TimeStudyResponse(BaseModel):
    id: int
    model_id: int
    station_id: int
    stage: str
    record_1: Optional[float]
    record_2: Optional[float]
    record_3: Optional[float]
    record_4: Optional[float]
    record_5: Optional[float]
    avg_ct: float
    final_ct: float
    uph: float
    is_stable: int
    comment: Optional[str]
    timestamp: datetime
    std_dev: float = 0.0
    cv_percent: float = 0.0
    min_ct: float = 0.0
    max_ct: float = 0.0

    @model_validator(mode="after")
    def compute_runtime_metrics(self) -> "TimeStudyResponse":
        records = [r for r in [self.record_1, self.record_2, self.record_3, self.record_4, self.record_5] if r is not None]
        if records:
            self.std_dev = round(statistics.stdev(records), 2) if len(records) > 1 else 0.0
            self.min_ct = round(min(records), 2)
            self.max_ct = round(max(records), 2)
            self.cv_percent = round((self.std_dev / self.avg_ct * 100), 2) if self.avg_ct > 0 else 0.0
        return self

    model_config = {"from_attributes": True}


class KPIResponse(BaseModel):
    id: int
    model_id: int
    stage: str
    stage_uph: float
    manpower: int
    upph: float
    timestamp: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Helper — cycle time calculations
# ---------------------------------------------------------------------------
def _get_station_query(db: Session, stage: Optional[StageEnum] = None, model_id: Optional[int] = None):
    query = db.query(Station)
    if model_id is not None:
        query = query.join(ModelStation, ModelStation.station_id == Station.id).filter(ModelStation.model_id == model_id)
    if stage:
        query = query.filter(Station.stage == stage.value)
    return query


def _assign_station_to_model(
    db: Session,
    model_id: int,
    station_id: int,
    sequence: Optional[int] = None,
) -> None:
    if not db.query(Model).filter(Model.id == model_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    if not db.query(Station).filter(Station.id == station_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Station not found")

    existing_assignment = db.query(ModelStation).filter(
        ModelStation.model_id == model_id,
        ModelStation.station_id == station_id
    ).first()
    if existing_assignment:
        if sequence is not None and existing_assignment.sequence != sequence:
            existing_assignment.sequence = sequence
        return

    db.add(ModelStation(model_id=model_id, station_id=station_id, sequence=sequence))


def _normalize_excel_count(value, default: Optional[int] = 1) -> Optional[int]:
    if pd.isna(value) or value is None:
        return default
    return int(value)


def compute_cycle_times(records: List[float]) -> dict:
    if not records:
        return {
            "avg_ct": 0.0, "std_dev": 0.0, "cv_percent": 0.0,
            "min_ct": 0.0, "max_ct": 0.0, "final_ct": 0.0,
            "uph": 0.0, "is_stable": 1,
        }

    filtered = records
    if len(records) >= 3:
        sorted_records = sorted(records)
        n = len(sorted_records)
        q1_idx = n // 4
        q3_idx = (3 * n) // 4
        q1 = sorted_records[q1_idx]
        q3 = sorted_records[q3_idx]
        iqr = q3 - q1
        lower_bound = q1 - 1.5 * iqr
        upper_bound = q3 + 1.5 * iqr
        filtered = [r for r in records if lower_bound <= r <= upper_bound]

    if not filtered:
        filtered = records

    min_ct = min(records)
    max_ct = max(records)
    avg_ct = sum(filtered) / len(filtered)
    std_dev = statistics.stdev(filtered) if len(filtered) > 1 else 0.0
    cv_percent = (std_dev / avg_ct * 100) if avg_ct > 0 else 0.0
    is_stable = 1 if cv_percent < 15 else 0

    if cv_percent < 10:
        allowance = 1.05
    elif cv_percent < 20:
        allowance = 1.10
    else:
        allowance = 1.15

    final_ct = avg_ct * allowance
    uph = SECONDS_PER_HOUR / final_ct if final_ct > 0 else 0.0

    return {
        "avg_ct": round(avg_ct, 2),
        "std_dev": round(std_dev, 2),
        "cv_percent": round(cv_percent, 2),
        "min_ct": round(min_ct, 2),
        "max_ct": round(max_ct, 2),
        "final_ct": round(final_ct, 2),
        "uph": round(uph, 2),
        "is_stable": is_stable,
    }


# ---------------------------------------------------------------------------
# Auth endpoints (Public)
# ---------------------------------------------------------------------------
@app.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(data: UserRegistration, db: Session = Depends(get_db)) -> UserResponse:
    """Public registration - creates pending user with username and password."""
    # Check for duplicate username
    existing = db.query(User).filter(User.username == data.username).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username already exists. Please choose a different username."
        )

    user = User(
        username=data.username,
        password_hash=hash_password(data.password),
        full_name=data.full_name,
        role=data.role.value,
        status="pending"
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@app.post("/login", response_model=LoginResponse)
def login(
    data: LoginRequest,
    db: Session = Depends(get_db)
) -> LoginResponse:
    """Login with username and password. Returns session cookie."""
    user = db.query(User).filter(User.username == data.username).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if user.status != "approved":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account not approved yet")
    if not user.password_hash or not verify_password(data.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    session_id = create_session(user.id, db)
    user_response = UserResponse(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        role=user.role,
        status=user.status
    )
    response = JSONResponse(content={"message": "Login successful", "user": user_response.model_dump()})
    response.set_cookie(key="session_id", value=session_id, httponly=True, max_age=86400)
    return response


@app.post("/logout")
def logout(
    db: Session = Depends(get_db),
    session_id: Optional[str] = Cookie(None)
):
    """Logout and invalidate session."""
    if session_id:
        delete_session(session_id, db)
    response = JSONResponse(content={"message": "Logged out successfully"})
    response.delete_cookie("session_id")
    return response


@app.post("/change-password")
def change_password(
    data: ChangePassword,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    """Change password for logged-in user."""
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    user.password_hash = hash_password(data.new_password)
    db.commit()
    return {"message": "Password changed successfully"}


@app.get("/me", response_model=UserResponse)
def get_current_user_info(user: User = Depends(get_current_user)) -> UserResponse:
    """Get current logged-in user info."""
    return UserResponse(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        role=user.role,
        status=user.status
    )


# ---------------------------------------------------------------------------
# Admin endpoints
# ---------------------------------------------------------------------------
@app.get("/admin/pending-users", response_model=List[UserResponse])
def get_pending_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_role([UserRole.admin]))
) -> List[UserResponse]:
    """List all pending users (Admin only)."""
    users = db.query(User).filter(User.status == "pending").all()
    return [
        UserResponse(id=u.id, username=u.username, full_name=u.full_name, role=u.role, status=u.status)
        for u in users
    ]


@app.post("/admin/approve/{user_id}", response_model=ApprovalResponse)
def approve_user(
    user_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_role([UserRole.admin]))
) -> ApprovalResponse:
    """Approve a pending user (Admin only)."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user.status != "pending":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="User is not pending")

    user.status = "approved"
    db.commit()
    db.refresh(user)

    return ApprovalResponse(
        message="User approved successfully",
        user=UserResponse(id=user.id, username=user.username, full_name=user.full_name, role=user.role, status=user.status),
        credentials=None
    )


@app.post("/admin/reject/{user_id}")
def reject_user(
    user_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_role([UserRole.admin]))
):
    """Reject a pending user (Admin only). User kept in DB with status=rejected."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user.status != "pending":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="User is not pending")

    user.status = "rejected"
    db.commit()
    return {"message": "User rejected"}


@app.get("/admin/users", response_model=List[UserResponse])
def get_all_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_role([UserRole.admin]))
) -> List[UserResponse]:
    """List all users (Admin only)."""
    users = db.query(User).all()
    return [
        UserResponse(id=u.id, username=u.username, full_name=u.full_name, role=u.role, status=u.status)
        for u in users
    ]


# ---------------------------------------------------------------------------
# Model endpoints
# ---------------------------------------------------------------------------
@app.post("/models", response_model=ModelResponse, status_code=status.HTTP_201_CREATED)
def create_model(
    model: ModelCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_role([UserRole.admin, UserRole.engineer]))
) -> ModelResponse:
    existing = db.query(Model).filter(Model.name == model.name).first()
    if existing:
        return JSONResponse(status_code=status.HTTP_200_OK, content={"id": existing.id, "name": existing.name})
    new_model = Model(name=model.name)
    db.add(new_model)
    db.commit()
    db.refresh(new_model)
    return new_model


@app.get("/models", response_model=List[ModelResponse])
def get_models(
    db: Session = Depends(get_db),
    _: User = Depends(require_role([UserRole.admin, UserRole.engineer, UserRole.technician]))
) -> List[ModelResponse]:
    return db.query(Model).all()


@app.delete("/models/{model_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_model(
    model_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_role([UserRole.admin]))
):
    model = db.query(Model).filter(Model.id == model_id).first()
    if not model:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    db.delete(model)
    db.commit()
    return None


# ---------------------------------------------------------------------------
# Station endpoints
# ---------------------------------------------------------------------------
@app.post("/stations", response_model=StationResponse, status_code=status.HTTP_201_CREATED)
def create_station(
    station: StationCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_role([UserRole.admin, UserRole.engineer]))
) -> StationResponse:
    existing_station = db.query(Station).filter(
        Station.name == station.name.strip(),
        Station.stage == station.stage.value
    ).first()
    new_station = existing_station

    if existing_station and (
        existing_station.resource_type != station.resource_type.value
        or existing_station.resource_count != station.resource_count
        or existing_station.devices_count != station.devices_count
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A station with this name and stage already exists with different resource settings"
        )

    if not new_station:
        station_data = station.model_dump(exclude={"model_id", "sequence"})
        station_data["name"] = station_data["name"].strip()
        station_data["stage"] = station.stage.value
        station_data["resource_type"] = station.resource_type.value
        new_station = Station(**station_data)
        db.add(new_station)
        db.flush()

    if station.model_id is not None:
        _assign_station_to_model(db, station.model_id, new_station.id, station.sequence)

    try:
        db.commit()
        db.refresh(new_station)
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Failed to create station: {exc}")
    return new_station


@app.get("/stations", response_model=List[StationResponse])
def get_stations(
    stage: Optional[StageEnum] = None,
    model_id: Optional[int] = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_role([UserRole.admin, UserRole.engineer, UserRole.technician]))
) -> List[StationResponse]:
    if model_id is not None and not db.query(Model).filter(Model.id == model_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    return _get_station_query(db, stage=stage, model_id=model_id).all()


@app.post("/models/{model_id}/stations", response_model=ModelStationResponse, status_code=status.HTTP_201_CREATED)
def assign_station_to_model(
    model_id: int,
    payload: ModelStationCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_role([UserRole.admin, UserRole.engineer]))
) -> ModelStationResponse:
    _assign_station_to_model(db, model_id, payload.station_id, payload.sequence)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Failed to assign station: {exc}")

    assignment = db.query(ModelStation).filter(
        ModelStation.model_id == model_id,
        ModelStation.station_id == payload.station_id
    ).first()
    return ModelStationResponse(
        model_id=assignment.model_id,
        station_id=assignment.station_id,
        sequence=assignment.sequence,
        station=assignment.station,
    )


@app.get("/models/{model_id}/stations", response_model=List[ModelStationResponse])
def get_model_stations(
    model_id: int,
    stage: Optional[StageEnum] = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_role([UserRole.admin, UserRole.engineer, UserRole.technician]))
) -> List[ModelStationResponse]:
    if not db.query(Model).filter(Model.id == model_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")

    query = (
        db.query(ModelStation)
        .join(Station, Station.id == ModelStation.station_id)
        .filter(ModelStation.model_id == model_id)
    )
    if stage:
        query = query.filter(Station.stage == stage.value)

    assignments = query.order_by(ModelStation.sequence.is_(None), ModelStation.sequence.asc(), Station.id.asc()).all()
    return [
        ModelStationResponse(
            model_id=assignment.model_id,
            station_id=assignment.station_id,
            sequence=assignment.sequence,
            station=assignment.station,
        )
        for assignment in assignments
    ]


@app.get("/stations/{station_id}/models", response_model=List[ModelResponse])
def get_station_models(
    station_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_role([UserRole.admin, UserRole.engineer, UserRole.technician]))
) -> List[ModelResponse]:
    if not db.query(Station).filter(Station.id == station_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Station not found")
    return (
        db.query(Model)
        .join(ModelStation, ModelStation.model_id == Model.id)
        .filter(ModelStation.station_id == station_id)
        .order_by(Model.name.asc())
        .all()
    )


@app.delete("/stations/{station_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_station(
    station_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_role([UserRole.admin]))
):
    station = db.query(Station).filter(Station.id == station_id).first()
    if not station:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Station not found")
    db.delete(station)
    db.commit()
    return None


# ---------------------------------------------------------------------------
# Time Study endpoints
# ---------------------------------------------------------------------------
@app.post("/time-study", response_model=TimeStudyResponse, status_code=status.HTTP_201_CREATED)
def save_time_study(
    ts: TimeStudyCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_role([UserRole.admin, UserRole.engineer, UserRole.technician]))
) -> TimeStudyResponse:
    if not db.query(Model).filter(Model.id == ts.model_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    if not db.query(Station).filter(Station.id == ts.station_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Station not found")
    if not db.query(ModelStation).filter(
        ModelStation.model_id == ts.model_id,
        ModelStation.station_id == ts.station_id
    ).first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Station is not assigned to the selected model"
        )

    metrics = compute_cycle_times(ts.records)
    padded = ts.records + [None] * (MAX_RECORDS - len(ts.records))
    record_data = {f"record_{i + 1}": padded[i] for i in range(MAX_RECORDS)}

    existing = db.query(TimeStudyRecord).filter_by(model_id=ts.model_id, station_id=ts.station_id).first()
    if existing:
        db.delete(existing)
        db.flush()

    new_ts = TimeStudyRecord(
        model_id=ts.model_id, station_id=ts.station_id, stage=ts.stage.value,
        avg_ct=metrics["avg_ct"], final_ct=metrics["final_ct"], uph=metrics["uph"],
        is_stable=metrics["is_stable"], comment=ts.comment, **record_data,
    )
    db.add(new_ts)

    try:
        db.commit()
        db.refresh(new_ts)
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Failed to save time study: {exc}")

    _update_kpi(ts.model_id, ts.stage.value, db)
    return new_ts


@app.get("/time-study/{model_id}", response_model=List[TimeStudyResponse])
def get_time_study(
    model_id: int,
    stage: Optional[StageEnum] = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_role([UserRole.admin, UserRole.engineer, UserRole.technician]))
) -> List[TimeStudyResponse]:
    if not db.query(Model).filter(Model.id == model_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    query = db.query(TimeStudyRecord).filter(TimeStudyRecord.model_id == model_id)
    if stage:
        query = query.filter(TimeStudyRecord.stage == stage.value)
    return query.all()


# ---------------------------------------------------------------------------
# KPI logic (internal)
# ---------------------------------------------------------------------------
def _update_kpi(model_id: int, stage: str, db: Session) -> None:
    records = db.query(TimeStudyRecord).filter_by(model_id=model_id, stage=stage).all()
    if not records:
        return

    stage_uph = min(r.uph for r in records)
    station_ids = [r.station_id for r in records]
    mp_stations = (
        db.query(Station)
        .filter(Station.id.in_(station_ids), Station.resource_type == ResourceTypeEnum.manpower.value)
        .all()
    )
    manpower = sum(s.resource_count for s in mp_stations) if mp_stations else 1
    if manpower == 0:
        manpower = 1

    kpi = KPIHistory(model_id=model_id, stage=stage, stage_uph=stage_uph, manpower=manpower, upph=stage_uph / manpower)
    db.add(kpi)
    try:
        db.commit()
    except Exception:
        db.rollback()


# ---------------------------------------------------------------------------
# KPI endpoint
# ---------------------------------------------------------------------------
@app.get("/kpi/{model_id}/{stage}", response_model=List[KPIResponse])
def get_kpi(
    model_id: int,
    stage: StageEnum,
    db: Session = Depends(get_db),
    _: User = Depends(require_role([UserRole.admin, UserRole.engineer, UserRole.technician]))
) -> List[KPIResponse]:
    return (
        db.query(KPIHistory)
        .filter_by(model_id=model_id, stage=stage.value)
        .order_by(KPIHistory.timestamp.desc())
        .all()
    )


# ---------------------------------------------------------------------------
# Master data upload
# ---------------------------------------------------------------------------
REQUIRED_STATION_COLS = {"Station", "Stage"}


@app.post("/upload-master-data", status_code=status.HTTP_200_OK)
async def upload_master_data(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: User = Depends(require_role([UserRole.admin, UserRole.engineer]))
) -> dict:
    if not file.filename.endswith((".xlsx", ".xls")):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only .xlsx / .xls files are accepted")

    try:
        contents = await file.read()
        df = pd.read_excel(BytesIO(contents))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Could not parse Excel file: {exc}")

    models_added = stations_added = 0

    for _, row in df.iterrows():
        if "Model" in df.columns and pd.notna(row.get("Model")):
            model_name = str(row["Model"]).strip()
            if model_name and not db.query(Model).filter_by(name=model_name).first():
                db.add(Model(name=model_name))
                models_added += 1

        if REQUIRED_STATION_COLS.issubset(df.columns):
            st_name = str(row.get("Station", "")).strip()
            stage = str(row.get("Stage", "")).strip()

            if not st_name or stage not in StageEnum._value2member_map_:
                continue

            res_type = str(row.get("ResourceType", ResourceTypeEnum.manpower.value)).strip()
            res_count = _normalize_excel_count(row.get("ResourceCount", 1))
            dev_count = _normalize_excel_count(row.get("DevicesCount", 1))

            station = db.query(Station).filter_by(name=st_name, stage=stage).first()
            if not station:
                station = Station(
                    name=st_name, stage=stage, resource_type=res_type,
                    resource_count=res_count, devices_count=dev_count,
                )
                db.add(station)
                db.flush()
                stations_added += 1

            model_name = str(row.get("Model", "")).strip() if "Model" in df.columns and pd.notna(row.get("Model")) else ""
            if model_name:
                model = db.query(Model).filter_by(name=model_name).first()
                sequence = _normalize_excel_count(row.get("Sequence", None), default=None) if "Sequence" in df.columns else None
                if model and not db.query(ModelStation).filter_by(model_id=model.id, station_id=station.id).first():
                    db.add(ModelStation(model_id=model.id, station_id=station.id, sequence=sequence))

    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Database error during import: {exc}")

    return {"message": "Master data uploaded successfully", "models_added": models_added, "stations_added": stations_added}


# ---------------------------------------------------------------------------
# Serve React static files (production mode)
# ---------------------------------------------------------------------------
SPA_DIR = os.path.join(os.path.dirname(__file__), "static")

if os.path.exists(SPA_DIR):
    app.mount("/assets", StaticFiles(directory=os.path.join(SPA_DIR, "assets")), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
async def serve_spa(full_path: str):
    """Serve React SPA for all non-API routes."""
    from fastapi.responses import FileResponse

    # API routes are handled by FastAPI
    if full_path.startswith("api"):
        from fastapi import HTTPException
        raise HTTPException(status_code=404)

    index_path = os.path.join(SPA_DIR, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path)
    return {"message": "Frontend not built. Run: cd frontend && npm run build"}


if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
