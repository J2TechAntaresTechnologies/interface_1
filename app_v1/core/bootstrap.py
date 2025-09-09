"""Bootstrap de base de datos y usuario admin inicial."""
from __future__ import annotations

from sqlalchemy import select
from .db import engine, SessionLocal
from .models import Base, User
from .security import hash_password
from .settings import settings


def init_db() -> None:
    Base.metadata.create_all(engine)
    # Índices auxiliares (idempotentes)
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS idx_sample_tag_ts ON sample(tag_id, ts_ns)")
            # Migraciones ligeras: columnas nuevas en 'tag'
            def has_column(table: str, col: str) -> bool:
                rows = conn.exec_driver_sql(f"PRAGMA table_info('{table}')").fetchall()
                return any(r[1] == col for r in rows)
            # eu
            if not has_column('tag', 'eu'):
                conn.exec_driver_sql("ALTER TABLE tag ADD COLUMN eu TEXT DEFAULT ''")
            if not has_column('tag', 'scale_mult'):
                conn.exec_driver_sql("ALTER TABLE tag ADD COLUMN scale_mult REAL DEFAULT 1.0")
            if not has_column('tag', 'scale_offset'):
                conn.exec_driver_sql("ALTER TABLE tag ADD COLUMN scale_offset REAL DEFAULT 0.0")
            if not has_column('tag', 'eng_min'):
                conn.exec_driver_sql("ALTER TABLE tag ADD COLUMN eng_min REAL")
            if not has_column('tag', 'eng_max'):
                conn.exec_driver_sql("ALTER TABLE tag ADD COLUMN eng_max REAL")
    except Exception:
        # No bloquear arranque si falla creación de índice
        pass


def ensure_admin_user() -> None:
    with SessionLocal() as s:
        exists = s.execute(select(User).where(User.username == settings.bootstrap_admin_user)).scalar_one_or_none()
        if not exists:
            user = User(
                username=settings.bootstrap_admin_user,
                full_name="Administrator",
                role="admin",
                hashed_password=hash_password(settings.bootstrap_admin_password),
            )
            s.add(user)
            s.commit()
