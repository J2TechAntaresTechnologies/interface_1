"""Generación de árbol de navegación basado en rol del usuario."""
from __future__ import annotations

from typing import List, Dict


NAV_ITEMS: List[Dict] = [
    {"title": "Dashboard", "path": "/", "icon": "home", "roles": ["admin", "operator", "viewer"]},
    {"title": "PLC Test", "path": "/plc_test", "icon": "cpu", "roles": ["admin", "operator"]},
    {"title": "Tendencias", "path": "/trends", "icon": "chart", "roles": ["admin", "operator", "viewer"]},
    {"title": "Alarmas", "path": "/alarms", "icon": "bell", "roles": ["admin", "operator", "viewer"]},
    {"title": "Patrón (Visión)", "path": "/pattern", "icon": "target", "roles": ["admin", "operator", "viewer"]},
    {"title": "Visión", "path": "/vision", "icon": "camera", "roles": ["admin", "operator"]},
    {"title": "Acerca", "path": "/about", "icon": "info", "roles": ["admin", "operator", "viewer"]},
    {"title": "Configuración", "path": "/settings", "icon": "settings", "roles": ["admin"]},
]


def filter_nav_for_role(role: str) -> List[Dict]:
    return [item for item in NAV_ITEMS if role in item.get("roles", [])]
