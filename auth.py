"""Authentication utilities for password hashing and session management."""
import secrets
import string
from datetime import datetime, timedelta
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from database import User, Session as UserSession

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    """Hash a password using bcrypt."""
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its hash."""
    return pwd_context.verify(plain_password, hashed_password)


def generate_random_password(length: int = 12) -> str:
    """Generate a secure random password."""
    chars = string.ascii_letters + string.digits + "!@#$%^&*"
    return ''.join(secrets.choice(chars) for _ in range(length))


def generate_username(full_name: str, db: Session) -> str:
    """Generate a unique username from full name."""
    import re
    base = re.sub(r'[^a-z]', '', full_name.lower().split()[0])
    if not base:
        base = "user"
    username = base
    counter = 1
    while db.query(User).filter(User.username == username).first():
        username = f"{base}{counter}"
        counter += 1
    return username


def create_session(user_id: int, db: Session, hours: int = 24) -> str:
    """Create a new session for a user and return the session_id."""
    session_id = secrets.token_urlsafe(32)
    expires_at = datetime.utcnow() + timedelta(hours=hours)
    session = UserSession(
        session_id=session_id,
        user_id=user_id,
        expires_at=expires_at
    )
    db.add(session)
    db.commit()
    return session_id


def get_user_from_session(session_id: str, db: Session) -> User | None:
    """Get user from session if valid and not expired."""
    session = db.query(UserSession).filter(
        UserSession.session_id == session_id,
        UserSession.expires_at > datetime.utcnow()
    ).first()
    if session:
        return session.user
    return None


def delete_session(session_id: str, db: Session) -> None:
    """Delete a session (logout)."""
    session = db.query(UserSession).filter(
        UserSession.session_id == session_id
    ).first()
    if session:
        db.delete(session)
        db.commit()