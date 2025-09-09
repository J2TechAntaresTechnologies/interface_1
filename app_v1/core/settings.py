"""Configuración de la aplicación (pydantic-settings)."""
from pydantic_settings import BaseSettings
from pydantic import Field


class Settings(BaseSettings):
    app_name: str = "SCADA Ligero"
    debug: bool = False
    secret_key: str = Field(default="change-this-secret", description="Clave para firmar cookies")
    session_cookie: str = "scada_session"
    session_ttl_seconds: int = 24 * 3600
    # Admin inicial (para bootstrap)
    bootstrap_admin_user: str = "admin"
    bootstrap_admin_password: str = "admin"

    # Conexión PLC Siemens (básico)
    plc_host: str = "127.0.0.1"
    plc_rack: int = 0
    plc_slot: int = 1
    plc_port: int = 102
    plc_timeout_ms: int = 3000

    # Historian / Retención
    history_retention_days: int = 7

    # Tema (UI): colores y fuente
    theme_bg: str = "#0f172a"
    theme_panel: str = "#0b1220"
    theme_text: str = "#e5e7eb"
    theme_muted: str = "#9ca3af"
    theme_accent: str = "#22c55e"
    theme_font: str = "system-ui, -apple-system, Segoe UI, Roboto, Ubuntu"

    class Config:
        env_file = ".env"


settings = Settings()
