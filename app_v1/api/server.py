from __future__ import annotations

from typing import Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request, Depends, Form, Response, HTTPException, Path
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from ..core.settings import settings
from ..core.bootstrap import init_db, ensure_admin_user
from ..core.models import User
from ..core.security import verify_password, create_session_token, load_session_token
from ..core.navigation import filter_nav_for_role
from ..core.db import SessionLocal
from ..core.tags import TagEngine, TagUpdate, decode_value, parse_s7_path
from sqlalchemy import select, delete
from typing import Dict
import os
import json
import asyncio
import time
import random
from ..vision import pattern as pattern_mod
import logging
logger = logging.getLogger("app")


def _update_env_file(updates: Dict[str, str], env_path: str = ".env") -> None:
    """Actualiza o crea .env preservando comentarios y otras líneas.
    Solo modifica claves presentes en 'updates'.
    """
    lines = []
    existing: Dict[str, str] = {}
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            lines = f.read().splitlines()
        for ln in lines:
            if ln.strip().startswith("#") or "=" not in ln:
                continue
            k, v = ln.split("=", 1)
            existing[k.strip()] = v
    # Reescribir líneas actualizadas
    new_lines = []
    updated_keys = set()
    for ln in lines:
        if ln.strip().startswith("#") or "=" not in ln:
            new_lines.append(ln)
            continue
        k, _ = ln.split("=", 1)
        key = k.strip()
        if key in updates:
            new_lines.append(f"{key}={updates[key]}")
            updated_keys.add(key)
        else:
            new_lines.append(ln)
    # Agregar nuevas claves que no existían
    for k, v in updates.items():
        if k not in existing and k not in updated_keys:
            new_lines.append(f"{k}={v}")
    with open(env_path, "w", encoding="utf-8") as f:
        f.write("\n".join(new_lines) + ("\n" if new_lines else ""))


app = FastAPI(title=settings.app_name)

templates = Jinja2Templates(directory="templates")
# Exponer settings a las plantillas (para tema, etc.)
templates.env.globals["settings"] = settings
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.on_event("startup")
def _on_startup() -> None:
    init_db()
    ensure_admin_user()
    # Lanzar tareas de fondo (simulación básica y estado PLC)
    _start_background_tasks()


@app.on_event("shutdown")
def _on_shutdown() -> None:
    _stop_background_tasks()


def get_current_user(request: Request) -> Optional[User]:
    token = request.cookies.get(settings.session_cookie)
    if not token:
        return None
    data = load_session_token(token)
    if not data:
        return None
    # Datos mínimos en token: {"uid": id, "username": str, "role": str}
    user = User(id=data.get("uid"), username=data.get("username"), role=data.get("role"), full_name="", hashed_password="")
    return user


def require_login(user: Optional[User] = Depends(get_current_user)) -> User:
    if not user:
        # Redirigir a login
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    return user


def require_admin(user: User = Depends(require_login)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Solo admin")
    return user


def require_operator_or_admin(user: User = Depends(require_login)) -> User:
    if user.role not in {"operator", "admin"}:
        raise HTTPException(status_code=403, detail="Requiere operador o admin")
    return user


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request, "title": "Login", "error": None})


@app.post("/login")
def login_action(request: Request, response: Response, username: str = Form(...), password: str = Form(...)):
    # Validación simple: consultar DB por usuario
    from sqlalchemy import select
    from ..core.db import SessionLocal
    from ..core.models import User as UserModel

    with SessionLocal() as s:
        u = s.execute(select(UserModel).where(UserModel.username == username)).scalar_one_or_none()
        if not u or not verify_password(password, u.hashed_password) or u.disabled:
            # Volver al login con error
            return templates.TemplateResponse(
                "login.html",
                {"request": request, "title": "Login", "error": "Credenciales inválidas"},
                status_code=401,
            )

        token = create_session_token({"uid": u.id, "username": u.username, "role": u.role})
        r = RedirectResponse(url="/", status_code=302)
        r.set_cookie(
            key=settings.session_cookie,
            value=token,
            httponly=True,
            max_age=settings.session_ttl_seconds,
            samesite="lax",
        )
        return r


@app.get("/logout")
def logout():
    r = RedirectResponse(url="/login", status_code=302)
    r.delete_cookie(key=settings.session_cookie)
    return r


@app.get("/", response_class=HTMLResponse)
def home(request: Request, user: User = Depends(require_login)):
    nav = filter_nav_for_role(user.role)
    plc_info = {
        "host": getattr(settings, "plc_host", ""),
        "rack": getattr(settings, "plc_rack", 0),
        "slot": getattr(settings, "plc_slot", 1),
        "port": getattr(settings, "plc_port", 102),
    }
    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "title": "Dashboard",
            "user": user,
            "nav": nav,
            "active_path": "/",
            "plc": plc_info,
        },
    )


@app.get("/plc_test", response_class=HTMLResponse)
def page_plc_test(request: Request, user: User = Depends(require_login)):
    nav = filter_nav_for_role(user.role)
    ctx = {
        "request": request,
        "title": "PLC Test",
        "user": user,
        "nav": nav,
        "active_path": "/plc_test",
        "plc_host": getattr(settings, "plc_host", ""),
        "plc_rack": getattr(settings, "plc_rack", 0),
        "plc_slot": getattr(settings, "plc_slot", 1),
        "plc_port": getattr(settings, "plc_port", 102),
        "plc_timeout_ms": getattr(settings, "plc_timeout_ms", 3000),
    }
    return templates.TemplateResponse("plc_test.html", ctx)


@app.get("/api/plc_test/vars")
def api_plc_test_vars_list(user: User = Depends(require_login)):
    from ..core.models import PlcTestVar
    with SessionLocal() as s:
        items = s.execute(select(PlcTestVar).order_by(PlcTestVar.order.asc(), PlcTestVar.id.asc())).scalars().all()
        return {"items": [
            {"id": it.id, "name": it.name, "path": it.path, "datatype": it.datatype, "enable": it.enable}
            for it in items
        ]}


@app.post("/api/plc_test/vars")
async def api_plc_test_vars_add(request: Request, user: User = Depends(require_operator_or_admin)):
    from ..core.models import PlcTestVar
    payload = await request.json()
    name = (payload.get("name") or "").strip()
    path = (payload.get("path") or "").strip()
    datatype = (payload.get("datatype") or "real").strip()
    if not name or not path:
        raise HTTPException(status_code=400, detail="name y path requeridos")
    with SessionLocal() as s:
        # calcular orden simple: max+1
        last = s.execute(select(PlcTestVar).order_by(PlcTestVar.order.desc(), PlcTestVar.id.desc())).scalars().first()
        ordv = (last.order + 1) if last else 1
        it = PlcTestVar(name=name, path=path, datatype=datatype, order=ordv)
        s.add(it)
        s.commit()
        s.refresh(it)
        return {"id": it.id}


@app.delete("/api/plc_test/vars/{var_id}")
def api_plc_test_vars_del(var_id: int = Path(...), user: User = Depends(require_operator_or_admin)):
    from ..core.models import PlcTestVar
    with SessionLocal() as s:
        s.execute(delete(PlcTestVar).where(PlcTestVar.id == var_id))
        s.commit()
    return {"ok": True}


@app.delete("/api/plc_test/vars")
def api_plc_test_vars_clear(user: User = Depends(require_operator_or_admin)):
    from ..core.models import PlcTestVar
    with SessionLocal() as s:
        s.execute(delete(PlcTestVar))
        s.commit()
    return {"ok": True}


@app.post("/api/plc_test/vars/bulk_save")
async def api_plc_test_vars_bulk_save(request: Request, user: User = Depends(require_operator_or_admin)):
    from ..core.models import PlcTestVar
    payload = await request.json()
    items = payload.get("items") or []
    with SessionLocal() as s:
        # Reemplazo completo para mantener orden
        s.execute(delete(PlcTestVar))
        s.commit()
        order = 1
        for it in items:
            name = (it.get("name") or "").strip()
            path = (it.get("path") or "").strip()
            dtype = (it.get("datatype") or "real").strip()
            if not name or not path:
                continue
            row = PlcTestVar(name=name, path=path, datatype=dtype, order=order, enable=bool(it.get("enable", True)))
            s.add(row)
            order += 1
        s.commit()
    return {"ok": True}


@app.patch("/api/plc_test/vars/{var_id}")
async def api_plc_test_vars_update(var_id: int = Path(...), request: Request = None, user: User = Depends(require_operator_or_admin)):
    from ..core.models import PlcTestVar
    payload = await request.json()
    with SessionLocal() as s:
        it = s.get(PlcTestVar, var_id)
        if not it:
            raise HTTPException(status_code=404, detail="Variable no encontrada")
        if "name" in payload and str(payload["name"]).strip():
            it.name = str(payload["name"]).strip()
        if "path" in payload and str(payload["path"]).strip():
            it.path = str(payload["path"]).strip()
        if "datatype" in payload and str(payload["datatype"]).strip():
            it.datatype = str(payload["datatype"]).strip()
        if "enable" in payload:
            it.enable = bool(payload["enable"])
        s.add(it)
        s.commit()
        s.refresh(it)
        return {"ok": True, "item": {"id": it.id, "name": it.name, "path": it.path, "datatype": it.datatype, "enable": it.enable}}


@app.get("/api/plc_test/vars/export")
def api_plc_test_vars_export(user: User = Depends(require_login)):
    from ..core.models import PlcTestVar
    with SessionLocal() as s:
        items = s.execute(select(PlcTestVar).order_by(PlcTestVar.order.asc(), PlcTestVar.id.asc())).scalars().all()
        data = {"items": [
            {"name": it.name, "path": it.path, "datatype": it.datatype, "enable": it.enable}
            for it in items
        ]}
    return JSONResponse(data)


@app.post("/api/plc_test/vars/import")
async def api_plc_test_vars_import(request: Request, user: User = Depends(require_operator_or_admin)):
    from ..core.models import PlcTestVar
    payload = await request.json()
    items = payload.get("items") or []
    with SessionLocal() as s:
        s.execute(delete(PlcTestVar))
        s.commit()
        order = 1
        for it in items:
            name = (it.get("name") or "").strip()
            path = (it.get("path") or "").strip()
            dtype = (it.get("datatype") or "real").strip()
            en = bool(it.get("enable", True))
            if not name or not path:
                continue
            s.add(PlcTestVar(name=name, path=path, datatype=dtype, enable=en, order=order))
            order += 1
        s.commit()
    return {"ok": True, "count": order-1}


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, user: User = Depends(require_admin)):
    nav = filter_nav_for_role(user.role)
    # Cargar tags para listado simple
    from ..core.models import Tag, AlarmDef
    with SessionLocal() as s:
        tags = s.execute(select(Tag)).scalars().all()
        alarms = s.execute(select(AlarmDef)).scalars().all()
    ctx = {
        "request": request,
        "title": "Configuración",
        "user": user,
        "nav": nav,
        "active_path": "/settings",
        # General / Sesión
        "app_name": settings.app_name,
        "debug": settings.debug,
        "session_ttl_seconds": settings.session_ttl_seconds,
        # THEME
        "theme_bg": getattr(settings, "theme_bg", "#0f172a"),
        "theme_panel": getattr(settings, "theme_panel", "#0b1220"),
        "theme_text": getattr(settings, "theme_text", "#e5e7eb"),
        "theme_muted": getattr(settings, "theme_muted", "#9ca3af"),
        "theme_accent": getattr(settings, "theme_accent", "#22c55e"),
        "theme_font": getattr(settings, "theme_font", "system-ui, -apple-system, Segoe UI, Roboto, Ubuntu"),
        # THEME defaults (para botón de restablecer)
        "def_theme_bg": "#0f172a",
        "def_theme_panel": "#0b1220",
        "def_theme_text": "#e5e7eb",
        "def_theme_muted": "#9ca3af",
        "def_theme_accent": "#22c55e",
        "def_theme_font": "system-ui, -apple-system, Segoe UI, Roboto, Ubuntu",
        # PLC
        "plc_host": getattr(settings, "plc_host", ""),
        "plc_rack": getattr(settings, "plc_rack", 0),
        "plc_slot": getattr(settings, "plc_slot", 1),
        "plc_port": getattr(settings, "plc_port", 102),
        "plc_timeout_ms": getattr(settings, "plc_timeout_ms", 3000),
        # Tags
        "tags": tags,
        # Alarmas
        "alarms": alarms,
        # Mensajes
        "msg": request.query_params.get("msg"),
        "err": request.query_params.get("err"),
    }
    return templates.TemplateResponse("settings.html", ctx)


@app.post("/settings/general")
def settings_save_general(
    request: Request,
    user: User = Depends(require_admin),
    app_name: str = Form(...),
    debug: Optional[str] = Form(None),
):
    dbg = bool(debug) and debug.lower() in {"1", "true", "on", "yes"}
    # Persistir en .env
    _update_env_file({"app_name": app_name, "debug": str(dbg).lower()})
    # Reflejar en memoria
    settings.app_name = app_name
    settings.debug = dbg
    request.app.title = app_name
    return RedirectResponse(url="/settings?msg=General%20guardado", status_code=303)


@app.post("/settings/session")
def settings_save_session(
    request: Request,
    user: User = Depends(require_admin),
    session_ttl_seconds: int = Form(...),
    secret_key: str = Form(""),
):
    updates = {"session_ttl_seconds": str(session_ttl_seconds)}
    if secret_key:
        updates["secret_key"] = secret_key
        settings.secret_key = secret_key
    _update_env_file(updates)
    settings.session_ttl_seconds = session_ttl_seconds
    return RedirectResponse(url="/settings?msg=Sesión%20guardada", status_code=303)


@app.post("/settings/theme")
def settings_save_theme(
    request: Request,
    user: User = Depends(require_admin),
    theme_bg: str = Form("#0f172a"),
    theme_panel: str = Form("#0b1220"),
    theme_text: str = Form("#e5e7eb"),
    theme_muted: str = Form("#9ca3af"),
    theme_accent: str = Form("#22c55e"),
    theme_font: str = Form("system-ui, -apple-system, Segoe UI, Roboto, Ubuntu"),
):
    # Persistir en .env
    _update_env_file({
        "theme_bg": theme_bg,
        "theme_panel": theme_panel,
        "theme_text": theme_text,
        "theme_muted": theme_muted,
        "theme_accent": theme_accent,
        "theme_font": theme_font,
    })
    # Reflejar en memoria (afecta render inmediato)
    settings.theme_bg = theme_bg
    settings.theme_panel = theme_panel
    settings.theme_text = theme_text
    settings.theme_muted = theme_muted
    settings.theme_accent = theme_accent
    settings.theme_font = theme_font
    # No requiere reinicio; base.html usa variables de settings
    return RedirectResponse(url="/settings?msg=Tema%20actualizado", status_code=303)


@app.post("/settings/plc")
def settings_save_plc(
    user: User = Depends(require_admin),
    plc_host: str = Form(...),
    plc_rack: int = Form(...),
    plc_slot: int = Form(...),
    plc_port: int = Form(102),
    plc_timeout_ms: int = Form(...),
):
    _update_env_file(
        {
            "plc_host": plc_host,
            "plc_rack": str(plc_rack),
            "plc_slot": str(plc_slot),
            "plc_port": str(plc_port),
            "plc_timeout_ms": str(plc_timeout_ms),
        }
    )
    settings.plc_host = plc_host
    settings.plc_rack = plc_rack
    settings.plc_slot = plc_slot
    settings.plc_port = plc_port
    settings.plc_timeout_ms = plc_timeout_ms
    return RedirectResponse(url="/settings?msg=PLC%20guardado", status_code=303)


@app.get("/api/plc/test")
async def api_plc_test(
    user: User = Depends(require_login),
    host: Optional[str] = None,
    rack: Optional[int] = None,
    slot: Optional[int] = None,
    port: Optional[int] = None,
    path: Optional[str] = None,
    size: Optional[int] = None,
):
    h = host or getattr(settings, "plc_host", "127.0.0.1")
    r = rack if rack is not None else getattr(settings, "plc_rack", 0)
    s = slot if slot is not None else getattr(settings, "plc_slot", 1)
    p = port if port is not None else getattr(settings, "plc_port", 102)
    try:
        import snap7

        def _connect_and_maybe_read() -> dict:
            client = snap7.client.Client()
            try:
                try:
                    client.set_connection_params(h.encode("utf-8"), p, r, s)
                    client.connect()
                except Exception:
                    client.connect(h, r, s)
                ok = bool(client.get_connected())
                if not ok:
                    return {"ok": False, "error": "no conectado"}
                if path:
                    # Intentar lectura del path usando parser del motor de tags
                    from ..core.tags import parse_s7_path
                    area, db, start, bit, sz = parse_s7_path(path)
                    if size is not None:
                        sz = int(size)
                    if area == "DB":
                        if db is None:
                            raise Exception("DB no especificado")
                        data = client.db_read(db, start, sz)
                    else:
                        from snap7.types import Areas
                        area_map = {"M": Areas.MK, "I": Areas.PE, "Q": Areas.PA, "DB": Areas.DB}
                        data = client.read_area(area_map[area], 0, start, sz)
                    # devolver algunos bytes para confirmar
                    return {"ok": True, "len": len(data)}
                return {"ok": True}
            finally:
                try:
                    client.disconnect()
                except Exception:
                    pass

        timeout_s = max(1.0, float(getattr(settings, "plc_timeout_ms", 3000)) / 1000.0)
        res = await asyncio.wait_for(asyncio.get_event_loop().run_in_executor(None, _connect_and_maybe_read), timeout=timeout_s)
        return res
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.get("/api/plc/read")
async def api_plc_read(
    user: User = Depends(require_login),
    host: Optional[str] = None,
    rack: Optional[int] = None,
    slot: Optional[int] = None,
    port: Optional[int] = None,
    timeout_ms: Optional[int] = None,
    path: str | None = None,
    datatype: str | None = None,
):
    if not path:
        raise HTTPException(status_code=400, detail="path requerido")
    h = host or getattr(settings, "plc_host", "127.0.0.1")
    r = rack if rack is not None else getattr(settings, "plc_rack", 0)
    s = slot if slot is not None else getattr(settings, "plc_slot", 1)
    p = port if port is not None else getattr(settings, "plc_port", 102)
    t_ms = timeout_ms if timeout_ms is not None else getattr(settings, "plc_timeout_ms", 3000)
    try:
        import snap7

        def _read_once() -> dict:
            cli = snap7.client.Client()
            try:
                try:
                    cli.set_connection_params(h.encode("utf-8"), p, r, s)
                    cli.connect()
                except Exception:
                    cli.connect(h, r, s)
                if not cli.get_connected():
                    return {"ok": False, "error": "no conectado"}
                area, db, start, bit, size = parse_s7_path(path)
                if area == "DB":
                    if db is None:
                        raise Exception("DB no especificado")
                    raw = cli.db_read(db, start, size)
                else:
                    from snap7.types import Areas
                    area_map = {"M": Areas.MK, "I": Areas.PE, "Q": Areas.PA, "DB": Areas.DB}
                    raw = cli.read_area(area_map[area], 0, start, size)
                vnum, vtxt = decode_value(datatype or "", raw, bit)
                return {"ok": True, "value_num": vnum, "value_txt": vtxt, "quality": 192}
            finally:
                try:
                    cli.disconnect()
                except Exception:
                    pass

        timeout_s = max(1.0, float(t_ms) / 1000.0)
        res = await asyncio.wait_for(asyncio.get_event_loop().run_in_executor(None, _read_once), timeout=timeout_s)
        return res
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.post("/api/plc/read_batch")
async def api_plc_read_batch(request: Request, user: User = Depends(require_login)):
    payload = await request.json()
    host = payload.get("host") or getattr(settings, "plc_host", "127.0.0.1")
    rack = payload.get("rack") if payload.get("rack") is not None else getattr(settings, "plc_rack", 0)
    slot = payload.get("slot") if payload.get("slot") is not None else getattr(settings, "plc_slot", 1)
    port = payload.get("port") if payload.get("port") is not None else getattr(settings, "plc_port", 102)
    timeout_ms = payload.get("timeout_ms") if payload.get("timeout_ms") is not None else getattr(settings, "plc_timeout_ms", 3000)
    items = payload.get("items") or []
    try:
        import snap7

        def _read_many() -> dict:
            cli = snap7.client.Client()
            out: list[dict] = []
            try:
                try:
                    cli.set_connection_params(host.encode("utf-8"), port, rack, slot)
                    cli.connect()
                except Exception:
                    cli.connect(host, rack, slot)
                if not cli.get_connected():
                    return {"ok": False, "error": "no conectado", "items": []}
                for it in items:
                    name = it.get("name") or it.get("path")
                    path = it.get("path")
                    dtype = it.get("datatype") or ""
                    try:
                        area, db, start, bit, size = parse_s7_path(path)
                        if area == "DB":
                            if db is None:
                                raise Exception("DB no especificado")
                            raw = cli.db_read(db, start, size)
                        else:
                            from snap7.types import Areas
                            area_map = {"M": Areas.MK, "I": Areas.PE, "Q": Areas.PA, "DB": Areas.DB}
                            raw = cli.read_area(area_map[area], 0, start, size)
                        vnum, vtxt = decode_value(dtype, raw, bit)
                        out.append({"name": name, "path": path, "ok": True, "value_num": vnum, "value_txt": vtxt})
                    except Exception as e:
                        out.append({"name": name, "path": path, "ok": False, "error": str(e)})
                return {"ok": True, "items": out}
            finally:
                try:
                    cli.disconnect()
                except Exception:
                    pass

        timeout_s = max(1.0, float(timeout_ms) / 1000.0)
        res = await asyncio.wait_for(asyncio.get_event_loop().run_in_executor(None, _read_many), timeout=timeout_s)
        return res
    except Exception as e:
        return {"ok": False, "error": str(e), "items": []}


@app.post("/api/plc/write")
async def api_plc_write(request: Request, user: User = Depends(require_operator_or_admin)):
    from ..core.tags import encode_value
    payload = await request.json()
    host = payload.get("host") or getattr(settings, "plc_host", "127.0.0.1")
    rack = payload.get("rack") if payload.get("rack") is not None else getattr(settings, "plc_rack", 0)
    slot = payload.get("slot") if payload.get("slot") is not None else getattr(settings, "plc_slot", 1)
    port = payload.get("port") if payload.get("port") is not None else getattr(settings, "plc_port", 102)
    timeout_ms = payload.get("timeout_ms") if payload.get("timeout_ms") is not None else getattr(settings, "plc_timeout_ms", 3000)
    path = (payload.get("path") or "").strip()
    datatype = (payload.get("datatype") or "").strip()
    if not path:
        raise HTTPException(status_code=400, detail="path requerido")
    if not datatype:
        raise HTTPException(status_code=400, detail="datatype requerido")
    value = payload.get("value")
    # coerción simple de strings
    def _coerce(dt: str, v):
        dt = (dt or "").lower()
        if dt in {"bool", "boolean"}:
            if isinstance(v, bool):
                return v
            return str(v).lower() in {"1", "true", "on", "yes"}
        if dt in {"int", "integer", "dint", "i32", "word", "uint", "u16", "dword", "udint", "u32", "byte", "u8"}:
            return int(float(v))
        if dt in {"float", "real"}:
            return float(v)
        return v
    value = _coerce(datatype, value)
    try:
        import snap7
        from snap7.types import Areas

        def _write_once() -> dict:
            cli = snap7.client.Client()
            try:
                try:
                    cli.set_connection_params(host.encode("utf-8"), port, rack, slot)
                    cli.connect()
                except Exception:
                    cli.connect(host, rack, slot)
                if not cli.get_connected():
                    return {"ok": False, "error": "no conectado"}
                area, db, start, bit, size = parse_s7_path(path)
                if bit is not None:
                    # leer byte actual, cambiar bit, escribir byte
                    if area == "DB":
                        if db is None:
                            raise Exception("DB no especificado")
                        cur = cli.db_read(db, start, 1)
                    else:
                        cur = cli.read_area({"M": Areas.MK, "I": Areas.PE, "Q": Areas.PA, "DB": Areas.DB}[area], 0, start, 1)
                    bval = 1 if (value is True or str(value).lower() in {"1", "true", "on", "yes"}) else 0
                    newb = bytearray(cur or b"\x00")
                    if bval:
                        newb[0] = newb[0] | (1 << bit)
                    else:
                        newb[0] = newb[0] & (~(1 << bit) & 0xFF)
                    if area == "DB":
                        cli.db_write(db, start, bytes(newb))
                    else:
                        cli.write_area({"M": Areas.MK, "I": Areas.PE, "Q": Areas.PA, "DB": Areas.DB}[area], 0, start, bytes(newb))
                    return {"ok": True}
                # encode and write full bytes
                data = encode_value(datatype, value, size)
                if area == "DB":
                    if db is None:
                        raise Exception("DB no especificado")
                    cli.db_write(db, start, data)
                else:
                    cli.write_area({"M": Areas.MK, "I": Areas.PE, "Q": Areas.PA, "DB": Areas.DB}[area], 0, start, data)
                return {"ok": True}
            finally:
                try:
                    cli.disconnect()
                except Exception:
                    pass

        timeout_s = max(1.0, float(timeout_ms) / 1000.0)
        res = await asyncio.wait_for(asyncio.get_event_loop().run_in_executor(None, _write_once), timeout=timeout_s)
        return res
    except Exception as e:
        return {"ok": False, "error": str(e)}

@app.post("/settings/user/password")
def settings_change_password(
    request: Request,
    user: User = Depends(require_admin),
    current_password: str = Form(...),
    new_password: str = Form(...),
    confirm_password: str = Form(...),
):
    if new_password != confirm_password:
        return RedirectResponse(url="/settings?err=Las%20contrase%C3%B1as%20no%20coinciden", status_code=303)
    from ..core.models import User as UserModel
    from ..core.security import hash_password
    with SessionLocal() as s:
        u = s.execute(select(UserModel).where(UserModel.id == user.id)).scalar_one_or_none()
        if not u or not verify_password(current_password, u.hashed_password):
            return RedirectResponse(url="/settings?err=Contrase%C3%B1a%20actual%20inv%C3%A1lida", status_code=303)
        u.hashed_password = hash_password(new_password)
        s.add(u)
        s.commit()
    return RedirectResponse(url="/settings?msg=Contrase%C3%B1a%20actualizada", status_code=303)


# ---- Tags CRUD minimal ----
@app.post("/settings/tags/add")
def settings_tags_add(
    user: User = Depends(require_admin),
    name: str = Form(...),
    path: str = Form(...),
    datatype: str = Form(...),
    scan_ms: int = Form(500),
    deadband: float = Form(0.0),
    enable: Optional[str] = Form(None),
    eu: Optional[str] = Form(""),
    scale_mult: float = Form(1.0),
    scale_offset: float = Form(0.0),
    eng_min: Optional[float] = Form(None),
    eng_max: Optional[float] = Form(None),
):
    from ..core.models import Tag
    en = bool(enable) and enable.lower() in {"1", "true", "on", "yes"}
    with SessionLocal() as s:
        t = Tag(name=name, path=path, datatype=datatype, scan_ms=scan_ms, deadband=deadband, enable=en,
                eu=(eu or ""), scale_mult=scale_mult, scale_offset=scale_offset, eng_min=eng_min, eng_max=eng_max)
        s.add(t)
        s.commit()
    # Recargar motor de tags en caliente
    _schedule_tag_engine_refresh()
    return RedirectResponse(url="/settings?msg=Tag%20creado", status_code=303)


@app.post("/settings/tags/{tag_id}/delete")
def settings_tags_delete(user: User = Depends(require_admin), tag_id: int = Path(...)):
    from ..core.models import Tag
    with SessionLocal() as s:
        s.execute(delete(Tag).where(Tag.id == tag_id))
        s.commit()
    _schedule_tag_engine_refresh()
    return RedirectResponse(url="/settings?msg=Tag%20eliminado", status_code=303)


@app.get("/settings/tags/{tag_id}/edit", response_class=HTMLResponse)
def settings_tags_edit_page(request: Request, tag_id: int = Path(...), user: User = Depends(require_admin)):
    from ..core.models import Tag
    with SessionLocal() as s:
        t = s.execute(select(Tag).where(Tag.id == tag_id)).scalar_one_or_none()
        if not t:
            raise HTTPException(status_code=404, detail="Tag no encontrado")
    nav = filter_nav_for_role(user.role)
    return templates.TemplateResponse("tag_edit.html", {
        "request": request, "title": f"Editar Tag #{t.id}", "user": user, "nav": nav, "active_path": "/settings",
        "tag": t,
    })


@app.post("/settings/tags/{tag_id}/update")
def settings_tags_update(
    tag_id: int = Path(...),
    user: User = Depends(require_admin),
    name: str = Form(...),
    path: str = Form(...),
    datatype: str = Form(...),
    scan_ms: int = Form(500),
    deadband: float = Form(0.0),
    enable: Optional[str] = Form(None),
    eu: Optional[str] = Form(""),
    scale_mult: float = Form(1.0),
    scale_offset: float = Form(0.0),
    eng_min: Optional[float] = Form(None),
    eng_max: Optional[float] = Form(None),
):
    from ..core.models import Tag
    en = bool(enable) and enable.lower() in {"1", "true", "on", "yes"}
    with SessionLocal() as s:
        t = s.execute(select(Tag).where(Tag.id == tag_id)).scalar_one_or_none()
        if not t:
            raise HTTPException(status_code=404, detail="Tag no encontrado")
        t.name = name
        t.path = path
        t.datatype = datatype
        t.scan_ms = scan_ms
        t.deadband = deadband
        t.enable = en
        t.eu = eu or ""
        t.scale_mult = scale_mult
        t.scale_offset = scale_offset
        t.eng_min = eng_min
        t.eng_max = eng_max
        s.add(t)
        s.commit()
    _schedule_tag_engine_refresh()
    return RedirectResponse(url="/settings?msg=Tag%20actualizado", status_code=303)


# ---- Alarmas CRUD minimal ----
@app.post("/settings/alarms/add")
def settings_alarms_add(
    user: User = Depends(require_admin),
    tag_id: int = Form(...),
    type: str = Form(...),
    threshold: float | None = Form(None),
    priority: int = Form(3),
    deadband: float = Form(0.0),
    enable: str | None = Form(None),
):
    from ..core.models import AlarmDef
    en = bool(enable) and enable.lower() in {"1", "true", "on", "yes"}
    with SessionLocal() as s:
        a = AlarmDef(tag_id=tag_id, type=type, threshold=threshold, priority=priority, deadband=deadband, enable=en)
        s.add(a)
        s.commit()
    return RedirectResponse(url="/settings?msg=Alarma%20creada", status_code=303)


@app.post("/settings/alarms/{alarm_id}/delete")
def settings_alarms_delete(user: User = Depends(require_admin), alarm_id: int = Path(...)):
    from ..core.models import AlarmDef
    with SessionLocal() as s:
        s.execute(delete(AlarmDef).where(AlarmDef.id == alarm_id))
        s.commit()
    return RedirectResponse(url="/settings?msg=Alarma%20eliminada", status_code=303)


# ---- Export/Import Config ----
@app.get("/settings/export")
def settings_export(user: User = Depends(require_admin)):
    from ..core.models import Tag, AlarmDef
    with SessionLocal() as s:
        tags = [
            {
                "name": t.name,
                "path": t.path,
                "datatype": t.datatype,
                "scan_ms": t.scan_ms,
                "deadband": t.deadband,
                "enable": t.enable,
                "eu": getattr(t, 'eu', ''),
                "scale_mult": getattr(t, 'scale_mult', 1.0),
                "scale_offset": getattr(t, 'scale_offset', 0.0),
                "eng_min": getattr(t, 'eng_min', None),
                "eng_max": getattr(t, 'eng_max', None),
            }
            for t in s.execute(select(Tag)).scalars().all()
        ]
        alarms = [
            {
                "tag_id": a.tag_id,
                "type": a.type,
                "threshold": a.threshold,
                "priority": a.priority,
                "deadband": a.deadband,
                "enable": a.enable,
            }
            for a in s.execute(select(AlarmDef)).scalars().all()
        ]
    payload = {
        "settings": {
            "app_name": settings.app_name,
            "debug": settings.debug,
            "session_ttl_seconds": settings.session_ttl_seconds,
            "plc": {
                "plc_host": getattr(settings, "plc_host", None),
                "plc_rack": getattr(settings, "plc_rack", None),
                "plc_slot": getattr(settings, "plc_slot", None),
                "plc_port": getattr(settings, "plc_port", None),
                "plc_timeout_ms": getattr(settings, "plc_timeout_ms", None),
            },
        },
        "tags": tags,
        "alarms": alarms,
        "version": 1,
    }
    return JSONResponse(payload)


@app.get("/settings/tags/export_csv")
def settings_tags_export_csv(user: User = Depends(require_admin)):
    from ..core.models import Tag
    rows = ["name,path,datatype,scan_ms,deadband,enable,eu,scale_mult,scale_offset,eng_min,eng_max"]
    with SessionLocal() as s:
        for t in s.execute(select(Tag)).scalars().all():
            def nv(x):
                return "" if x is None else str(x)
            rows.append(
                ",".join([
                    t.name,
                    t.path,
                    t.datatype,
                    str(t.scan_ms),
                    str(t.deadband),
                    "1" if t.enable else "0",
                    nv(getattr(t, 'eu', '')),
                    nv(getattr(t, 'scale_mult', 1.0)),
                    nv(getattr(t, 'scale_offset', 0.0)),
                    nv(getattr(t, 'eng_min', None)),
                    nv(getattr(t, 'eng_max', None)),
                ])
            )
    csv = "\n".join(rows) + "\n"
    headers = {"Content-Disposition": "attachment; filename=tags.csv"}
    return Response(content=csv, media_type="text/csv", headers=headers)


@app.post("/settings/import")
def settings_import(user: User = Depends(require_admin), payload: str = Form(...)):
    from ..core.models import Tag, AlarmDef
    try:
        data = json.loads(payload)
    except Exception:
        return RedirectResponse(url="/settings?err=JSON%20inv%C3%A1lido", status_code=303)

    st = data.get("settings", {})
    if st:
        app_name = st.get("app_name")
        if app_name is not None:
            settings.app_name = app_name
        if "debug" in st:
            settings.debug = bool(st.get("debug"))
        if "session_ttl_seconds" in st:
            settings.session_ttl_seconds = int(st.get("session_ttl_seconds"))
        plc = st.get("plc", {}) or {}
        for k in ("plc_host", "plc_rack", "plc_slot", "plc_port", "plc_timeout_ms"):
            if k in plc and plc[k] is not None:
                setattr(settings, k, plc[k])
        # Persistir a .env
        updates = {
            "app_name": settings.app_name,
            "debug": str(settings.debug).lower(),
            "session_ttl_seconds": str(settings.session_ttl_seconds),
        }
        for k in ("plc_host", "plc_rack", "plc_slot", "plc_port", "plc_timeout_ms"):
            v = getattr(settings, k, None)
            if v is not None:
                updates[k] = str(v)
        _update_env_file(updates)

    with SessionLocal() as s:
        # Upsert tags por nombre
        tags = data.get("tags", []) or []
        for t in tags:
            name = t.get("name")
            if not name:
                continue
            existing = s.execute(select(Tag).where(Tag.name == name)).scalar_one_or_none()
            fields = dict(
                path=t.get("path", ""),
                datatype=t.get("datatype", "str"),
                scan_ms=int(t.get("scan_ms", 500) or 500),
                deadband=float(t.get("deadband", 0.0) or 0.0),
                enable=bool(t.get("enable", True)),
                eu=t.get("eu", ""),
                scale_mult=float(t.get("scale_mult", 1.0) or 1.0),
                scale_offset=float(t.get("scale_offset", 0.0) or 0.0),
                eng_min=(t.get("eng_min") if t.get("eng_min") is not None else None),
                eng_max=(t.get("eng_max") if t.get("eng_max") is not None else None),
            )
            if existing:
                for k, v in fields.items():
                    setattr(existing, k, v)
                s.add(existing)
            else:
                s.add(Tag(name=name, **fields))
        s.commit()

        # Alarmas: se importan con tag_id tal cual (simple). En futuro resolver por nombre.
        alarms = data.get("alarms", []) or []
        for a in alarms:
            ad = AlarmDef(
                tag_id=int(a.get("tag_id")),
                type=a.get("type", "high"),
                threshold=a.get("threshold"),
                priority=int(a.get("priority", 3) or 3),
                deadband=float(a.get("deadband", 0.0) or 0.0),
                enable=bool(a.get("enable", True)),
            )
            s.add(ad)
        s.commit()

    # Si se importaron tags/ajustes, refrescar motor de tags
    _schedule_tag_engine_refresh()
    return RedirectResponse(url="/settings?msg=Configuraci%C3%B3n%20importada", status_code=303)


@app.get("/api/nav")
def api_nav(user: User = Depends(require_login)):
    return {"items": filter_nav_for_role(user.role)}


# ---------------- WebSocket + background publishers -----------------

_ws_clients: set[WebSocket] = set()
_bg_tasks: list[asyncio.Task] = []
_sim_values: dict[int, float] = {}
_tag_engine: TagEngine | None = None

def _schedule_tag_engine_refresh() -> None:
    try:
        if _tag_engine is not None:
            asyncio.get_event_loop().create_task(_tag_engine.refresh())
    except Exception:
        pass


def _start_background_tasks() -> None:
    loop = asyncio.get_event_loop()
    _bg_tasks.append(loop.create_task(_plc_status_loop()))
    _bg_tasks.append(loop.create_task(_alarms_loop()))
    _bg_tasks.append(loop.create_task(_retention_loop()))
    # Motor de tags (produce muestras reales y deltas)
    def on_tag_update(u: TagUpdate) -> None:
        # Broadcast no-async desde hilos de executor: usar ensure_future
        asyncio.get_event_loop().call_soon_threadsafe(asyncio.create_task, _broadcast({
            "type": "tag",
            "tag_id": u.tag_id,
            "ts": u.ts_ns,
            "value_num": u.value_num,
            "value_txt": u.value_txt,
            "quality": u.quality,
        }))
    global _tag_engine
    _tag_engine = TagEngine(on_update=on_tag_update)
    _bg_tasks.append(loop.create_task(_tag_engine.start()))


def _stop_background_tasks() -> None:
    for t in list(_bg_tasks):
        t.cancel()
    _bg_tasks.clear()
    # Detener motor de tags
    if _tag_engine is not None:
        try:
            asyncio.get_event_loop().create_task(_tag_engine.stop())
        except Exception:
            pass


async def _broadcast(msg: dict) -> None:
    dead: list[WebSocket] = []
    for ws in list(_ws_clients):
        try:
            await ws.send_json(msg)
        except Exception:
            dead.append(ws)
    for ws in dead:
        try:
            _ws_clients.discard(ws)
            await ws.close()
        except Exception:
            pass


async def _plc_status_check_once() -> dict:
    h = getattr(settings, "plc_host", "127.0.0.1")
    r = getattr(settings, "plc_rack", 0)
    s = getattr(settings, "plc_slot", 1)
    p = getattr(settings, "plc_port", 102)
    try:
        import snap7

        def _sync_connect() -> bool:
            client = snap7.client.Client()
            try:
                client.set_connection_params(h.encode("utf-8"), p, r, s)
                client.connect()
            except Exception:
                client.connect(h, r, s)
            ok = bool(client.get_connected())
            client.disconnect()
            return ok

        timeout_s = max(1.0, float(getattr(settings, "plc_timeout_ms", 3000)) / 1000.0)
        ok = await asyncio.wait_for(asyncio.get_event_loop().run_in_executor(None, _sync_connect), timeout=timeout_s)
        return {"ok": ok}
    except Exception as e:
        return {"ok": False, "error": str(e)}


async def _plc_status_loop() -> None:
    while True:
        try:
            res = await _plc_status_check_once()
            await _broadcast({"type": "plc", **res})
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("plc_status_loop error")
        await asyncio.sleep(5)


async def _curves_sim_loop() -> None:
    from ..core.models import TrendCurve
    while True:
        try:
            # leer curvas habilitadas
            with SessionLocal() as s:
                curves = s.execute(select(TrendCurve).where(TrendCurve.enable == True)).scalars().all()  # noqa: E712
            now_ns = time.time_ns()
            for c in curves:
                prev = _sim_values.get(c.id, random.uniform(40, 60))
                # ruido suave
                val = max(0.0, min(100.0, prev + random.uniform(-3, 3)))
                _sim_values[c.id] = val
                await _broadcast({"type": "curve", "id": c.id, "name": c.name, "ts": now_ns, "value": val, "color": c.color})
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("curves_sim_loop error")
        await asyncio.sleep(1)


async def _alarms_loop() -> None:
    from ..core.models import AlarmEvt
    while True:
        try:
            with SessionLocal() as s:
                # Conteo simple de activas por estado
                count = s.execute(select(AlarmEvt).where(AlarmEvt.state == "active")).scalars().all()
                active = len(count)
            await _broadcast({"type": "alarms", "active": active})
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("alarms_loop error")
        await asyncio.sleep(5)


async def _retention_loop() -> None:
    # Limpieza periódica del histórico según settings.history_retention_days
    from ..core.models import Sample
    while True:
        try:
            days = getattr(settings, "history_retention_days", 7)
            if days and days > 0:
                cutoff_ns = int(time.time() * 1e9) - int(days * 86400 * 1e9)
                with SessionLocal() as s:
                    s.execute(delete(Sample).where(Sample.ts_ns < cutoff_ns))
                    s.commit()
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("retention_loop error")
        # Ejecutar cada hora
        await asyncio.sleep(3600)


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    _ws_clients.add(ws)
    # Bienvenida: enviar estado PLC inicial
    try:
        res = await _plc_status_check_once()
        await ws.send_json({"type": "plc", **res})
    except Exception:
        pass
    try:
        while True:
            # Mantener la conexión viva (leer pings opcionalmente)
            await ws.receive_text()
    except WebSocketDisconnect:
        _ws_clients.discard(ws)
    except Exception:
        _ws_clients.discard(ws)

# -------------------- REST: Trends, Alarms, Tags ---------------------

@app.get("/api/trends")
def api_trends_list(user: User = Depends(require_login)):
    from ..core.models import TrendCurve
    with SessionLocal() as s:
        items = s.execute(select(TrendCurve).order_by(TrendCurve.id.asc())).scalars().all()
        return {
            "items": [
                {
                    "id": t.id,
                    "name": t.name,
                    "color": t.color,
                    "conn": t.conn,
                    "area": t.area,
                    "db": t.db,
                    "offset": t.offset,
                    "size": t.size,
                    "enable": t.enable,
                }
                for t in items
            ]
        }


@app.post("/api/trends")
async def api_trends_add(request: Request, user: User = Depends(require_admin)):
    from ..core.models import TrendCurve
    payload = await request.json()
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Nombre requerido")
    color = payload.get("color") or "#22c55e"
    conn = payload.get("conn") or "siemens"
    area = payload.get("area") or "DB"
    db = int(payload.get("db") or 1)
    offset = int(payload.get("offset") or 0)
    size = payload.get("size") or "REAL"
    enable = bool(payload.get("enable", True))
    with SessionLocal() as s:
        t = TrendCurve(name=name, color=color, conn=conn, area=area, db=db, offset=offset, size=size, enable=enable)
        s.add(t)
        s.commit()
        s.refresh(t)
        return {"id": t.id}


@app.delete("/api/trends/{curve_id}")
def api_trends_delete(curve_id: int = Path(...), user: User = Depends(require_admin)):
    from ..core.models import TrendCurve
    with SessionLocal() as s:
        s.execute(delete(TrendCurve).where(TrendCurve.id == curve_id))
        s.commit()
    return {"ok": True}


@app.get("/api/alarms/active_count")
def api_alarms_active_count(user: User = Depends(require_login)):
    from ..core.models import AlarmEvt
    with SessionLocal() as s:
        items = s.execute(select(AlarmEvt).where(AlarmEvt.state.in_(["active", "ack"])) ).scalars().all()
        return {"active": len(items)}


@app.get("/api/tags/latest")
def api_tags_latest(user: User = Depends(require_login)):
    from ..core.models import Tag, Sample
    out = []
    with SessionLocal() as s:
        tags = s.execute(select(Tag)).scalars().all()
        for t in tags:
            smp = s.execute(select(Sample).where(Sample.tag_id == t.id).order_by(Sample.ts_ns.desc()).limit(1)).scalar_one_or_none()
            out.append({
                "tag": {"id": t.id, "name": t.name, "datatype": t.datatype, "eu": getattr(t, 'eu', '')},
                "sample": ({
                    "ts_ns": smp.ts_ns,
                    "value_num": smp.value_num,
                    "value_txt": smp.value_txt,
                    "quality": smp.quality,
                } if smp else None)
            })
    return {"items": out}


@app.get("/api/alarms/active")
def api_alarms_active(user: User = Depends(require_login), min_priority: int | None = None):
    from ..core.models import AlarmEvt, AlarmDef, Tag
    with SessionLocal() as s:
        evts = s.execute(select(AlarmEvt).where(AlarmEvt.state.in_(["active", "ack"])) ).scalars().all()
        out = []
        for e in evts:
            d = s.execute(select(AlarmDef).where(AlarmDef.id == e.def_id)).scalar_one_or_none()
            if not d:
                continue
            if min_priority is not None and d.priority is not None:
                # prioridad 1 = alta, 5 = baja. Mostrar si d.priority <= min_priority
                try:
                    if int(d.priority) > int(min_priority):
                        continue
                except Exception:
                    pass
            t = s.execute(select(Tag).where(Tag.id == d.tag_id)).scalar_one_or_none()
            out.append({
                "id": e.id,
                "state": e.state,
                "ts_active": e.ts_active,
                "ts_ack": e.ts_ack,
                "ts_return": e.ts_return,
                "def": {
                    "id": d.id,
                    "type": d.type,
                    "threshold": d.threshold,
                    "priority": d.priority,
                    "deadband": d.deadband,
                    "tag_id": d.tag_id,
                    "tag_name": t.name if t else str(d.tag_id),
                }
            })
        return {"items": out}


@app.post("/api/alarms/{evt_id}/ack")
def api_alarms_ack(evt_id: int = Path(...), user: User = Depends(require_operator_or_admin)):
    from ..core.models import AlarmEvt
    with SessionLocal() as s:
        e = s.execute(select(AlarmEvt).where(AlarmEvt.id == evt_id)).scalar_one_or_none()
        if not e:
            raise HTTPException(status_code=404, detail="Evento no encontrado")
        if e.state not in {"active", "ack"}:
            return {"ok": True}
        if not e.ts_ack:
            e.ts_ack = int(time.time() * 1e9)
        e.state = "ack"
        e.by = user.username
        s.add(e)
        s.commit()
    return {"ok": True}


@app.post("/api/alarms/ack_all")
def api_alarms_ack_all(user: User = Depends(require_operator_or_admin)):
    from ..core.models import AlarmEvt
    with SessionLocal() as s:
        evts = s.execute(select(AlarmEvt).where(AlarmEvt.state.in_(["active", "ack"])) ).scalars().all()
        now_ns = int(time.time() * 1e9)
        for e in evts:
            if not e.ts_ack:
                e.ts_ack = now_ns
            e.state = "ack"
            e.by = user.username
            s.add(e)
        s.commit()
    return {"ok": True, "count": len(evts)}


@app.get("/api/history")
def api_history(
    user: User = Depends(require_login),
    tag_id: int | None = None,
    from_ns: int | None = None,
    to_ns: int | None = None,
    max_points: int = 500,
):
    if not tag_id:
        raise HTTPException(status_code=400, detail="tag_id requerido")
    import time as _time
    if to_ns is None:
        to_ns = _time.time_ns()
    if from_ns is None:
        # último minuto
        from_ns = to_ns - 60 * 1_000_000_000
    from ..core.models import Sample
    with SessionLocal() as s:
        items = s.execute(
            select(Sample)
            .where(Sample.tag_id == tag_id, Sample.ts_ns >= from_ns, Sample.ts_ns <= to_ns)
            .order_by(Sample.ts_ns.asc())
        ).scalars().all()
        n = len(items)
        if n == 0:
            return {"items": []}
        step = max(1, (n + max_points - 1) // max_points)
        out = []
        for i in range(0, n, step):
            smp = items[i]
            out.append({
                "ts_ns": smp.ts_ns,
                "value_num": smp.value_num,
                "value_txt": smp.value_txt,
                "quality": smp.quality,
            })
        return {"items": out, "count": n, "downsample": step}


@app.get("/api/history.csv")
def api_history_csv(
    user: User = Depends(require_login),
    tag_id: int | None = None,
    from_ns: int | None = None,
    to_ns: int | None = None,
    max_points: int = 10000,
):
    if not tag_id:
        raise HTTPException(status_code=400, detail="tag_id requerido")
    import time as _time
    if to_ns is None:
        to_ns = _time.time_ns()
    if from_ns is None:
        from_ns = to_ns - 60 * 1_000_000_000
    from ..core.models import Sample
    with SessionLocal() as s:
        items = s.execute(
            select(Sample)
            .where(Sample.tag_id == tag_id, Sample.ts_ns >= from_ns, Sample.ts_ns <= to_ns)
            .order_by(Sample.ts_ns.asc())
        ).scalars().all()
    # Downsample sencillo
    n = len(items)
    step = max(1, (n + max_points - 1) // max_points)
    rows = ["ts_ns,value_num,value_txt,quality"]
    for i in range(0, n, step):
        smp = items[i]
        rows.append(f"{smp.ts_ns},{'' if smp.value_num is None else smp.value_num},{'' if smp.value_txt is None else smp.value_txt},{smp.quality}")
    csv = "\n".join(rows) + "\n"
    headers = {"Content-Disposition": f"attachment; filename=history_tag_{tag_id}.csv"}
    return Response(content=csv, media_type="text/csv", headers=headers)


# -------------------- Páginas simples (Trends, Alarmas, Visión) ---------------------

@app.get("/trends", response_class=HTMLResponse)
def page_trends(request: Request, user: User = Depends(require_login)):
    nav = filter_nav_for_role(user.role)
    return templates.TemplateResponse(
        "trends.html",
        {"request": request, "title": "Tendencias", "user": user, "nav": nav, "active_path": "/trends"},
    )


@app.get("/alarms", response_class=HTMLResponse)
def page_alarms(request: Request, user: User = Depends(require_login)):
    nav = filter_nav_for_role(user.role)
    return templates.TemplateResponse(
        "alarms.html",
        {"request": request, "title": "Alarmas", "user": user, "nav": nav, "active_path": "/alarms"},
    )


@app.get("/vision", response_class=HTMLResponse)
def page_vision(request: Request, user: User = Depends(require_login)):
    nav = filter_nav_for_role(user.role)
    return templates.TemplateResponse(
        "page.html",
        {"request": request, "title": "Visión", "user": user, "nav": nav, "active_path": "/vision"},
    )


@app.get("/about", response_class=HTMLResponse)
def page_about(request: Request, user: User = Depends(require_login)):
    import sys
    import fastapi as _fastapi
    import sqlalchemy as _sa
    try:
        import snap7 as _s7
        s7v = getattr(_s7, '__version__', 'installed')
    except Exception:
        s7v = 'no instalado'
    nav = filter_nav_for_role(user.role)
    return templates.TemplateResponse(
        "about.html",
        {
            "request": request,
            "title": "Acerca de",
            "user": user,
            "nav": nav,
            "active_path": "/about",
            "app_name": settings.app_name,
            "py_version": sys.version.split()[0],
            "fastapi_version": getattr(_fastapi, '__version__', ''),
            "sa_version": getattr(_sa, '__version__', ''),
            "snap7_version": s7v,
            "plc_host": getattr(settings, 'plc_host', ''),
            "plc_rack": getattr(settings, 'plc_rack', 0),
            "plc_slot": getattr(settings, 'plc_slot', 1),
            "plc_port": getattr(settings, 'plc_port', 102),
        },
    )


# -------------------- Patrón (Visión) ---------------------

@app.get("/pattern", response_class=HTMLResponse)
def page_pattern(request: Request, user: User = Depends(require_login)):
    nav = filter_nav_for_role(user.role)
    return templates.TemplateResponse(
        "pattern.html",
        {"request": request, "title": "Patrón (Visión)", "user": user, "nav": nav, "active_path": "/pattern"},
    )


@app.get("/api/pattern/status")
def api_pattern_status(user: User = Depends(require_login)):
    p = pattern_mod.state.get()
    if not p:
        return {"has_pattern": False}
    x, y, w, h = p.bbox
    return {
        "has_pattern": True,
        "area": p.area,
        "bbox": {"x": x, "y": y, "w": w, "h": h},
    }


@app.post("/api/pattern/clear")
def api_pattern_clear(user: User = Depends(require_operator_or_admin)):
    pattern_mod.state.clear()
    return {"ok": True}


@app.post("/api/pattern/extract")
async def api_pattern_extract(request: Request, user: User = Depends(require_operator_or_admin)):
    form = await request.form()
    file = form.get("file")
    if not file:
        raise HTTPException(status_code=400, detail="Archivo requerido")
    # parámetros
    def _int(name: str, default: int) -> int:
        try:
            return int(form.get(name) or default)
        except Exception:
            return default
    def _bool(name: str, default: bool) -> bool:
        v = str(form.get(name) or ("1" if default else "0")).lower()
        return v in {"1", "true", "on", "yes"}
    mode = (form.get("mode") or "canny").strip()
    blur = _int("blur", 5)
    canny1 = _int("canny1", 50)
    canny2 = _int("canny2", 150)
    thresh = _int("thresh", 128)
    invert = _bool("invert", False)
    min_area = _int("min_area", 200)
    params = pattern_mod.PatternParams(mode=mode, blur=blur, canny1=canny1, canny2=canny2, thresh=thresh, invert=invert, min_area=min_area)
    # Cargar imagen
    import numpy as _np
    import cv2 as _cv2
    content = await file.read()
    arr = _np.frombuffer(content, dtype=_np.uint8)
    img = _cv2.imdecode(arr, _cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(status_code=400, detail="Imagen inválida")
    pat, preview = pattern_mod.extract_pattern(img, params)
    if not pat:
        return {"ok": False, "error": "No se detectó contorno"}
    pattern_mod.state.set(pat)
    preview_b64 = pattern_mod.encode_png_b64(preview)
    x, y, w, h = pat.bbox
    return {"ok": True, "area": pat.area, "bbox": {"x": x, "y": y, "w": w, "h": h}, "preview": preview_b64}


@app.post("/api/pattern/compare")
async def api_pattern_compare(request: Request, user: User = Depends(require_login)):
    payload = await request.json()
    img_b64 = payload.get("image_b64")
    if not img_b64:
        raise HTTPException(status_code=400, detail="image_b64 requerido")
    # parámetros opcionales (si no, usa defaults)
    def _b(v):
        if isinstance(v, bool):
            return v
        if v is None:
            return False
        try:
            return str(v).lower() in {"1", "true", "on", "yes"}
        except Exception:
            return False
    def _int(name, default):
        try: return int(payload.get(name) if payload.get(name) is not None else default)
        except Exception: return default
    def _float(name, default):
        try: return float(payload.get(name) if payload.get(name) is not None else default)
        except Exception: return default
    params = pattern_mod.PatternParams(
        mode=(payload.get("mode") or "canny").strip(),
        blur=_int("blur", 5),
        canny1=_int("canny1", 50),
        canny2=_int("canny2", 150),
        thresh=_int("thresh", 128),
        invert=_b(payload.get("invert")),
        min_area=_int("min_area", 200),
        erode=_int("erode", 0),
        dilate=_int("dilate", 0),
        alpha=_float("alpha", 1.0),
        beta=_float("beta", 0.0),
        roi_x=payload.get("roi_x"),
        roi_y=payload.get("roi_y"),
        roi_w=payload.get("roi_w"),
        roi_h=payload.get("roi_h"),
        compare_mode=(payload.get("compare_mode") or "shape").strip(),
    )
    try:
        img = pattern_mod.decode_data_url(img_b64)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Imagen inválida: {e}")
    # Usar parámetros del patrón si se solicita
    if _b(payload.get("use_pattern_params")):
        pat = pattern_mod.state.get()
        if pat is not None:
            params = pat.params
    res = pattern_mod.compare_frame(img, params)
    # Logging opcional
    if _b(payload.get("log")):
        try:
            import csv, os, time
            path = "scada_vision_log.csv"
            file_exists = os.path.exists(path)
            with open(path, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if not file_exists:
                    w.writerow(["ts","method","similarity_pct","bbox","roi","params_mode"])
                w.writerow([
                    int(time.time()*1000),
                    res.get("method"),
                    res.get("similarity_pct"),
                    res.get("bbox"),
                    {"x": params.roi_x, "y": params.roi_y, "w": params.roi_w, "h": params.roi_h},
                    params.mode,
                ])
        except Exception:
            logger.exception("vision log error")
    return res


@app.post("/api/pattern/extract_frame")
async def api_pattern_extract_frame(request: Request, user: User = Depends(require_operator_or_admin)):
    payload = await request.json()
    img_b64 = payload.get("image_b64")
    if not img_b64:
        raise HTTPException(status_code=400, detail="image_b64 requerido")
    def _b(v):
        if isinstance(v, bool):
            return v
        if v is None:
            return False
        try:
            return str(v).lower() in {"1", "true", "on", "yes"}
        except Exception:
            return False
    def _int(name, default):
        try: return int(payload.get(name) if payload.get(name) is not None else default)
        except Exception: return default
    def _float(name, default):
        try: return float(payload.get(name) if payload.get(name) is not None else default)
        except Exception: return default
    params = pattern_mod.PatternParams(
        mode=(payload.get("mode") or "canny").strip(),
        blur=_int("blur", 5),
        canny1=_int("canny1", 50), 
        canny2=_int("canny2", 150),
        thresh=_int("thresh", 128),
        invert=_b(payload.get("invert")),
        min_area=_int("min_area", 200),
        erode=_int("erode", 0),
        dilate=_int("dilate", 0),
        alpha=_float("alpha", 1.0),
        beta=_float("beta", 0.0),
        roi_x=payload.get("roi_x"),
        roi_y=payload.get("roi_y"),
        roi_w=payload.get("roi_w"),
        roi_h=payload.get("roi_h"),
        compare_mode=(payload.get("compare_mode") or "shape").strip(),
    )
    try:
        img = pattern_mod.decode_data_url(img_b64)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Imagen inválida: {e}")
    pat, preview = pattern_mod.extract_pattern(img, params)
    if not pat:
        return {"ok": False, "error": "No se detectó contorno"}
    pattern_mod.state.set(pat)
    preview_b64 = pattern_mod.encode_png_b64(preview)
    x, y, w, h = pat.bbox
    return {"ok": True, "area": pat.area, "bbox": {"x": x, "y": y, "w": w, "h": h}, "preview": preview_b64}


@app.post("/api/pattern/preview_mask")
async def api_pattern_preview_mask(request: Request, user: User = Depends(require_login)):
    payload = await request.json()
    img_b64 = payload.get("image_b64")
    if not img_b64:
        raise HTTPException(status_code=400, detail="image_b64 requerido")
    def _b(v):
        if isinstance(v, bool): return v
        return str(v).lower() in {"1","true","on","yes"}
    def _int(name, default):
        try: return int(payload.get(name) if payload.get(name) is not None else default)
        except Exception: return default
    def _float(name, default):
        try: return float(payload.get(name) if payload.get(name) is not None else default)
        except Exception: return default
    params = pattern_mod.PatternParams(
        mode=(payload.get("mode") or "canny").strip(),
        blur=_int("blur", 5),
        canny1=_int("canny1", 50),
        canny2=_int("canny2", 150),
        thresh=_int("thresh", 128),
        invert=_b(payload.get("invert")),
        min_area=_int("min_area", 200),
        erode=_int("erode", 0),
        dilate=_int("dilate", 0),
        alpha=_float("alpha", 1.0),
        beta=_float("beta", 0.0),
        roi_x=payload.get("roi_x"),
        roi_y=payload.get("roi_y"),
        roi_w=payload.get("roi_w"),
        roi_h=payload.get("roi_h"),
    )
    try:
        img = pattern_mod.decode_data_url(img_b64)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Imagen inválida: {e}")
    mask = pattern_mod.preview_mask(img, params)
    # codificar máscara a PNG
    import cv2 as _cv2
    ok, buf = _cv2.imencode('.png', mask)
    if not ok:
        raise HTTPException(status_code=500, detail="No se pudo codificar máscara")
    import base64
    b64 = base64.b64encode(buf).decode('ascii')
    return {"mask_b64": f"data:image/png;base64,{b64}"}


@app.get("/api/pattern/log.csv")
def api_pattern_log_csv(user: User = Depends(require_login)):
    import os
    path = "scada_vision_log.csv"
    if not os.path.exists(path):
        return Response(content="ts,method,similarity_pct,bbox,roi,params_mode\n", media_type="text/csv")
    with open(path, 'rb') as f:
        data = f.read()
    headers = {"Content-Disposition": "attachment; filename=vision_log.csv"}
    return Response(content=data, media_type="text/csv", headers=headers)


@app.get("/api/pattern/mask.png")
def api_pattern_mask_png(user: User = Depends(require_login)):
    pat = pattern_mod.state.get()
    if not pat:
        raise HTTPException(status_code=404, detail="No hay patrón cargado")
    import cv2 as _cv2
    ok, buf = _cv2.imencode('.png', pat.mask)
    if not ok:
        raise HTTPException(status_code=500, detail="No se pudo codificar PNG")
    headers = {"Content-Disposition": "attachment; filename=pattern_mask.png"}
    return Response(content=buf.tobytes(), media_type="image/png", headers=headers)


@app.post("/api/pattern/save")
async def api_pattern_save(request: Request, user: User = Depends(require_operator_or_admin)):
    pat = pattern_mod.state.get()
    if not pat:
        raise HTTPException(status_code=400, detail="No hay patrón en memoria")
    name = (await request.json()).get("name") if (request.headers.get("content-type","" ).startswith("application/json")) else None
    import cv2 as _cv2, json as _json, time as _time
    ok, buf = _cv2.imencode('.png', pat.mask)
    if not ok:
        raise HTTPException(status_code=500, detail="No se pudo codificar máscara")
    from ..core.models import VisionPattern
    with SessionLocal() as s:
        import json as _json
        params_json = _json.dumps({k: v for k, v in vars(pat.params).items()})
        vp = VisionPattern(
            name=(name or ""),
            created_ns=_time.time_ns(),
            img_w=pat.img_w, img_h=pat.img_h,
            bbox_x=pat.bbox[0], bbox_y=pat.bbox[1], bbox_w=pat.bbox[2], bbox_h=pat.bbox[3],
            params_json=params_json,
            mask_png=buf.tobytes(),
        )
        s.add(vp)
        s.commit()
        s.refresh(vp)
        return {"ok": True, "id": vp.id}


@app.get("/api/pattern/list")
def api_pattern_list(user: User = Depends(require_login)):
    from ..core.models import VisionPattern
    with SessionLocal() as s:
        items = s.execute(select(VisionPattern).order_by(VisionPattern.id.desc())).scalars().all()
        return {"items": [
            {"id": it.id, "name": it.name, "created_ns": it.created_ns, "img_w": it.img_w, "img_h": it.img_h, "bbox": {"x": it.bbox_x, "y": it.bbox_y, "w": it.bbox_w, "h": it.bbox_h}}
            for it in items
        ]}


@app.post("/api/pattern/load_latest")
def api_pattern_load_latest(user: User = Depends(require_operator_or_admin)):
    from ..core.models import VisionPattern
    import cv2 as _cv2, json as _json, numpy as _np
    with SessionLocal() as s:
        it = s.execute(select(VisionPattern).order_by(VisionPattern.id.desc())).scalars().first()
        if not it:
            raise HTTPException(status_code=404, detail="No hay patrones guardados")
        arr = _np.frombuffer(it.mask_png, dtype=_np.uint8)
    # Decode outside session
    mask = _cv2.imdecode(arr, _cv2.IMREAD_GRAYSCALE)
    params_dict = _json.loads(it.params_json)
    params = pattern_mod.PatternParams(**params_dict)
    pat = pattern_mod.pattern_from_mask(mask, params)
    if not pat:
        raise HTTPException(status_code=500, detail="No se pudo reconstruir patrón")
    pattern_mod.state.set(pat)
    return {"ok": True, "id": it.id}


@app.post("/api/pattern/overlay")
async def api_pattern_overlay(request: Request, user: User = Depends(require_login)):
    payload = await request.json()
    img_b64 = payload.get("image_b64")
    if not img_b64:
        raise HTTPException(status_code=400, detail="image_b64 requerido")
    pat = pattern_mod.state.get()
    if not pat:
        raise HTTPException(status_code=400, detail="No hay patrón cargado")
    def _b(v):
        if isinstance(v, bool): return v
        return str(v).lower() in {"1","true","on","yes"}
    try:
        img = pattern_mod.decode_data_url(img_b64)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Imagen inválida: {e}")
    # Construir params (para máscara actual opcional)
    params = pat.params if _b(payload.get("use_pattern_params")) else pattern_mod.PatternParams(
        mode=(payload.get("mode") or "canny").strip(),
        blur=int(payload.get("blur") or 5),
        canny1=int(payload.get("canny1") or 50),
        canny2=int(payload.get("canny2") or 150),
        thresh=int(payload.get("thresh") or 128),
        invert=_b(payload.get("invert")),
        min_area=int(payload.get("min_area") or 200),
        erode=int(payload.get("erode") or 0),
        dilate=int(payload.get("dilate") or 0),
        alpha=float(payload.get("alpha") or 1.0),
        beta=float(payload.get("beta") or 0.0),
        roi_x=payload.get("roi_x"), roi_y=payload.get("roi_y"), roi_w=payload.get("roi_w"), roi_h=payload.get("roi_h"),
    )
    _, fmask = pattern_mod._preprocess(img, params)
    blend = pattern_mod.overlay_blend(img, pat, fmask)
    import cv2 as _cv2, base64
    ok, buf = _cv2.imencode('.png', blend)
    if not ok:
        raise HTTPException(status_code=500, detail="No se pudo codificar overlay")
    b64 = base64.b64encode(buf).decode('ascii')
    return {"overlay_b64": f"data:image/png;base64,{b64}"}


@app.post("/api/pattern/diff")
async def api_pattern_diff(request: Request, user: User = Depends(require_login)):
    payload = await request.json()
    img_b64 = payload.get("image_b64")
    if not img_b64:
        raise HTTPException(status_code=400, detail="image_b64 requerido")
    pat = pattern_mod.state.get()
    if not pat:
        raise HTTPException(status_code=400, detail="No hay patrón cargado")
    def _b(v):
        if isinstance(v, bool): return v
        return str(v).lower() in {"1","true","on","yes"}
    try:
        img = pattern_mod.decode_data_url(img_b64)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Imagen inválida: {e}")
    # usar params del patrón si se pide
    params = pat.params if _b(payload.get("use_pattern_params")) else pattern_mod.PatternParams(
        mode=(payload.get("mode") or "canny").strip(),
        blur=int(payload.get("blur") or 5),
        canny1=int(payload.get("canny1") or 50),
        canny2=int(payload.get("canny2") or 150),
        thresh=int(payload.get("thresh") or 128),
        invert=_b(payload.get("invert")),
        min_area=int(payload.get("min_area") or 200),
        erode=int(payload.get("erode") or 0),
        dilate=int(payload.get("dilate") or 0),
        alpha=float(payload.get("alpha") or 1.0),
        beta=float(payload.get("beta") or 0.0),
        roi_x=payload.get("roi_x"), roi_y=payload.get("roi_y"), roi_w=payload.get("roi_w"), roi_h=payload.get("roi_h"),
    )
    _, mask = pattern_mod._preprocess(img, params)  # uso interno, mismo pipeline que preview
    metr = pattern_mod.metrics_and_overlay(pat.mask, mask)
    import cv2 as _cv2, base64
    ok, buf = _cv2.imencode('.png', metr["overlay"])
    if not ok:
        raise HTTPException(status_code=500, detail="No se pudo codificar overlay")
    b64 = base64.b64encode(buf).decode('ascii')
    return {"iou": metr["iou"], "precision": metr["precision"], "recall": metr["recall"], "overlay_b64": f"data:image/png;base64,{b64}"}
