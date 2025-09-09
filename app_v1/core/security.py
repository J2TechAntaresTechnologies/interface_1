"""Seguridad: hashing de contraseñas y sesiones firmadas (cookies)."""
from __future__ import annotations

from datetime import timedelta
from typing import Optional

from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from passlib.context import CryptContext

from .settings import settings


pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return pwd_context.verify(password, hashed)


def get_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret_key=settings.secret_key, salt="session")


def create_session_token(data: dict, expires_seconds: Optional[int] = None) -> str:
    s = get_serializer()
    # La expiración se valida al cargar (max_age)
    return s.dumps(data)


def load_session_token(token: str) -> Optional[dict]:
    s = get_serializer()
    try:
        return s.loads(token, max_age=settings.session_ttl_seconds)
    except SignatureExpired:
        return None
    except BadSignature:
        return None

