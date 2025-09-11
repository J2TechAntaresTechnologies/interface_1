"""Motor de tags: escaneo periódico, deadband y persistencia.

Esta implementación inicial soporta rutas S7 tipo DB (p. ej. DB1.DBD0, DB1.DBW0, DB1.DBB0, DB1.DBX0.1)
y datatypes básicos (int, float, bool, str). El valor se guarda en `Sample` y se
emite por callback `on_update` cuando supera deadband o cambia para tipos no numéricos.
"""
from __future__ import annotations

import asyncio
import math
import time
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Tuple

from sqlalchemy import select

from .db import SessionLocal
from .models import Tag, Sample, AlarmDef, AlarmEvt
from .settings import settings


# Tipos y utilidades ---------------------------------------------------------


@dataclass
class TagUpdate:
    tag_id: int
    ts_ns: int
    value_num: Optional[float]
    value_txt: Optional[str]
    quality: int  # 192=Good, 0=Bad


def parse_s7_path(path: str) -> Tuple[str, Optional[int], int, Optional[int], int]:
    """Parsea path S7 y devuelve (area, db, start, bit, size_bytes).

    Soporta:
    - DB: `DB{n}.DBD{off}`, `DB{n}.DBW{off}`, `DB{n}.DBB{off}`, `DB{n}.DBX{off}.{bit}`
    - M: `MD{off}`, `MW{off}`, `MB{off}`, `MX{off}.{bit}`
    - I: `ID{off}`, `IW{off}`, `IB{off}`, `IX{off}.{bit}`
    - Q: `QD{off}`, `QW{off}`, `QB{off}`, `QX{off}.{bit}`
    """
    p = path.strip().upper()
    # DB area variant
    if p.startswith("DB"):
        try:
            db_part, field = p.split(".", 1)
            assert db_part.startswith("DB")
            db = int(db_part[2:])
            if field.startswith("DBD"):
                off = int(field[3:])
                return ("DB", db, off, None, 4)
            elif field.startswith("DBW"):
                off = int(field[3:])
                return ("DB", db, off, None, 2)
            elif field.startswith("DBB"):
                off = int(field[3:])
                return ("DB", db, off, None, 1)
            elif field.startswith("DBX"):
                rest = field[3:]
                off_s, bit_s = rest.split(".")
                off = int(off_s)
                bit = int(bit_s)
                if bit < 0 or bit > 7:
                    raise ValueError("Bit debe estar entre 0..7")
                return ("DB", db, off, bit, 1)
            else:
                raise ValueError(f"Formato DB no soportado: {path}")
        except Exception as e:
            raise ValueError(f"Path inválido '{path}': {e}")

    # Helper for M/I/Q areas
    def _parse_miq(area_letter: str) -> Tuple[str, Optional[int], int, Optional[int], int]:
        prefix = area_letter
        if p.startswith(prefix + "D"):
            off = int(p[2:])
            return (area_letter, None, off, None, 4)
        if p.startswith(prefix + "W"):
            off = int(p[2:])
            return (area_letter, None, off, None, 2)
        if p.startswith(prefix + "B"):
            off = int(p[2:])
            return (area_letter, None, off, None, 1)
        if p.startswith(prefix + "X"):
            rest = p[2:]
            off_s, bit_s = rest.split(".")
            off = int(off_s)
            bit = int(bit_s)
            if bit < 0 or bit > 7:
                raise ValueError("Bit debe estar entre 0..7")
            return (area_letter, None, off, bit, 1)
        raise ValueError(f"Formato {area_letter} no soportado: {path}")

    if p.startswith("M"):
        return _parse_miq("M")
    if p.startswith("I"):
        return _parse_miq("I")
    if p.startswith("Q"):
        return _parse_miq("Q")

    raise ValueError(f"Área no soportada en path: {path}")


def _bytes_to_int(b: bytes, signed: bool = True) -> int:
    # S7 usa big endian
    return int.from_bytes(b, byteorder="big", signed=signed)


def decode_value(datatype: str, raw: bytes, bit: Optional[int]) -> Tuple[Optional[float], Optional[str]]:
    dt = (datatype or "").strip().lower()
    if bit is not None:
        # Extraer bit dentro de raw[0]
        v = 1 if ((raw[0] >> bit) & 1) else 0
        return float(v), "true" if v else "false"
    if dt in ("int", "integer"):
        # tamaño según longitud de raw
        val = _bytes_to_int(raw, signed=True)
        return float(val), str(val)
    if dt in ("float", "real"):
        import struct

        if len(raw) == 4:
            # Big-endian 32-bit float (S7 REAL)
            val = struct.unpack(">f", raw)[0]
            return float(val), f"{val}"
        # Si no es de 4 bytes, intentar como entero
        val = _bytes_to_int(raw, signed=True)
        return float(val), str(val)
    if dt in ("bool", "boolean"):
        v = 1 if raw and raw[0] != 0 else 0
        return float(v), "true" if v else "false"
    if dt in ("word", "uint", "u16"):
        val = _bytes_to_int(raw[-2:], signed=False)
        return float(val), str(val)
    if dt in ("dword", "udint", "u32"):
        val = _bytes_to_int(raw[-4:], signed=False)
        return float(val), str(val)
    if dt in ("dint", "i32"):
        val = _bytes_to_int(raw[-4:], signed=True)
        return float(val), str(val)
    if dt in ("byte", "u8"):
        val = raw[0]
        return float(val), str(val)
    if dt in ("str", "string", "s7string"):
        try:
            if len(raw) >= 2:
                max_len = raw[0]
                cur_len = raw[1]
                cur_len = min(cur_len, max_len, max(0, len(raw) - 2))
                txt = bytes(raw[2:2+cur_len]).decode('latin-1', errors='ignore')
                return None, txt
            else:
                return None, raw.decode('latin-1', errors='ignore')
        except Exception:
            return None, raw.hex()
    # str genérica u otros: devolver hex como texto y None numérico
    return None, raw.hex()


def encode_value(datatype: str, value, size_bytes: int) -> bytes:
    """Codifica un valor python al formato de bytes S7 (big-endian) según datatype.

    No maneja cadenas S7 completas (S7String) por simplicidad; para strings se
    recomienda escribir bytes crudos con layout conocido desde DB.
    """
    dt = (datatype or "").strip().lower()
    if dt in ("bool", "boolean"):
        return b"\x01" if (value is True or str(value).lower() in {"1", "true", "on", "yes"}) else b"\x00"
    if dt in ("int", "integer"):
        iv = int(value)
        ln = 2 if size_bytes in (0, 1, 2) else 4 if size_bytes >= 4 else size_bytes
        return int(iv).to_bytes(ln, byteorder="big", signed=True)
    if dt in ("dint", "i32"):
        iv = int(value)
        return int(iv).to_bytes(4, byteorder="big", signed=True)
    if dt in ("word", "uint", "u16"):
        iv = int(value)
        return int(iv & 0xFFFF).to_bytes(2, byteorder="big", signed=False)
    if dt in ("dword", "udint", "u32"):
        iv = int(value)
        return int(iv & 0xFFFFFFFF).to_bytes(4, byteorder="big", signed=False)
    if dt in ("byte", "u8"):
        iv = int(value)
        return int(iv & 0xFF).to_bytes(1, byteorder="big", signed=False)
    if dt in ("float", "real"):
        import struct
        return struct.pack(">f", float(value))
    if dt in ("str", "string", "s7string"):
        # Escribir strings sin conocer longitud máxima puede corromper layout.
        # Devolver error claro para que la API responda apropiadamente.
        raise ValueError("Escritura de string no soportada sin layout explícito")
    # Fallback: intentar int por tamaño
    try:
        iv = int(value)
        ln = max(1, int(size_bytes or 1))
        return int(iv).to_bytes(ln, byteorder="big", signed=False)
    except Exception as e:
        raise ValueError(f"No se puede codificar valor para tipo '{datatype}': {e}")


def passed_deadband(prev: Optional[float], curr: Optional[float], deadband: float) -> bool:
    if prev is None or curr is None:
        return True
    if not math.isfinite(prev) or not math.isfinite(curr):
        return True
    return abs(curr - prev) >= max(deadband, 0.0)


# Engine ---------------------------------------------------------------------


class TagEngine:
    def __init__(self, on_update: Callable[[TagUpdate], None]) -> None:
        self._on_update = on_update
        self._tasks: list[asyncio.Task] = []
        self._stop = asyncio.Event()
        self._prev_num: Dict[int, Optional[float]] = {}
        self._refreshing = asyncio.Lock()

    async def start(self) -> None:
        """Crea tareas por cada grupo de scan_ms."""
        await self._spawn_groups_from_db()

    async def stop(self) -> None:
        self._stop.set()
        await self._cancel_tasks()

    async def _scan_loop(self, period_ms: int, items: list[Tag]) -> None:
        # Crear cliente S7 persistente con reconexión
        try:
            import snap7  # noqa: F401
            from snap7 import client as s7client
        except Exception:
            # Sin snap7 disponible; salir del loop
            return

        cli = s7client.Client()
        backoff = 0.5

        def _connect() -> None:
            nonlocal backoff
            try:
                cli.set_connection_params(
                    settings.plc_host.encode("utf-8"),
                    getattr(settings, "plc_port", 102),
                    getattr(settings, "plc_rack", 0),
                    getattr(settings, "plc_slot", 1),
                )
                cli.connect()
                backoff = 0.5
            except Exception:
                # Fallback sin puerto
                try:
                    cli.connect(settings.plc_host, settings.plc_rack, settings.plc_slot)
                    backoff = 0.5
                except Exception:
                    # No conectado
                    pass

        def _ensure_conn() -> bool:
            try:
                if not cli.get_connected():
                    _connect()
                return bool(cli.get_connected())
            except Exception:
                return False

        while not self._stop.is_set():
            t0 = time.perf_counter()
            try:
                ok = await asyncio.get_event_loop().run_in_executor(None, _ensure_conn)
                if not ok:
                    # Reintento con backoff
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2, 5.0)
                else:
                    # Leer todos los tags del grupo
                    await asyncio.get_event_loop().run_in_executor(None, self._scan_batch, cli, items)
            except asyncio.CancelledError:
                break
            except Exception:
                pass
            # Esperar al siguiente tick
            dt = (time.perf_counter() - t0) * 1000.0
            sleep_ms = max(0.0, period_ms - dt)
            await asyncio.sleep(sleep_ms / 1000.0)
        try:
            cli.disconnect()
        except Exception:
            pass

    def _scan_batch(self, cli, items: list[Tag]) -> None:
        now_ns = time.time_ns()
        for t in items:
            try:
                area, db, start, bit, size = parse_s7_path(t.path)
                if area == "DB":
                    if db is None:
                        raise ValueError("DB no especificado")
                    # Para strings, intentar leer tamaño mayor típico S7 (max 254)
                    if (t.datatype or '').lower() in ("str", "string", "s7string"):
                        for sz in (254, 64, 32):
                            try:
                                raw = cli.db_read(db, start, sz)
                                break
                            except Exception:
                                raw = b""
                        if not raw:
                            raise RuntimeError("No se pudo leer string")
                    else:
                        raw = cli.db_read(db, start, size)
                else:
                    # Otras áreas: M/I/Q
                    from snap7.types import Areas
                    area_map = {"M": Areas.MK, "I": Areas.PE, "Q": Areas.PA, "DB": Areas.DB}
                    raw = cli.read_area(area_map[area], 0, start, size)
                vnum, vtxt = decode_value(t.datatype, raw, bit)
                # Aplicar escala a valores numéricos (ingeniería)
                if vnum is not None:
                    try:
                        vnum = (vnum * float(t.scale_mult or 1.0)) + float(t.scale_offset or 0.0)
                        if t.eng_min is not None:
                            vnum = max(vnum, float(t.eng_min))
                        if t.eng_max is not None:
                            vnum = min(vnum, float(t.eng_max))
                    except Exception:
                        pass
                prev = self._prev_num.get(t.id)
                changed = passed_deadband(prev, vnum, float(t.deadband or 0.0)) if t.datatype.lower() in ("int", "integer", "float", "real") else (vtxt is not None and str(prev) != vtxt)
                if changed:
                    self._prev_num[t.id] = vnum
                    # Persistir muestra
                    self._save_sample(t.id, now_ns, vnum, vtxt, 192)
                    # Notificar
                    self._on_update(TagUpdate(tag_id=t.id, ts_ns=now_ns, value_num=vnum, value_txt=vtxt, quality=192))
                # Evaluar alarmas (usa valor actual)
                self._eval_alarms(t.id, vnum, vtxt, now_ns)
            except Exception:
                # Fallo en lectura: registrar BAD sin persistir (o persistir si se desea)
                self._on_update(TagUpdate(tag_id=t.id, ts_ns=now_ns, value_num=None, value_txt=None, quality=0))

    async def _cancel_tasks(self) -> None:
        for t in list(self._tasks):
            t.cancel()
        for t in list(self._tasks):
            try:
                await t
            except Exception:
                pass
        self._tasks.clear()

    async def _spawn_groups_from_db(self) -> None:
        # Cargar configuración actual de tags y levantar tareas por grupo
        with SessionLocal() as s:
            tags = s.execute(select(Tag).where(Tag.enable == True)).scalars().all()  # noqa: E712
        groups: Dict[int, list[Tag]] = {}
        for t in tags:
            groups.setdefault(int(t.scan_ms or 500), []).append(t)
            self._prev_num.setdefault(t.id, None)
        for period_ms, items in groups.items():
            self._tasks.append(asyncio.create_task(self._scan_loop(period_ms, items)))

    async def refresh(self) -> None:
        """Recarga dinámica de tags sin reiniciar el servidor.

        Cancela las tareas actuales y crea nuevas en base a los tags de DB.
        """
        async with self._refreshing:
            # Cancelar tareas activas
            await self._cancel_tasks()
            # Resetear bandera de stop para nuevos loops
            self._stop = asyncio.Event()
            # Levantar grupos nuevamente
            await self._spawn_groups_from_db()

    @staticmethod
    def _save_sample(tag_id: int, ts_ns: int, value_num: Optional[float], value_txt: Optional[str], quality: int) -> None:
        with SessionLocal() as s:
            smp = Sample(tag_id=tag_id, ts_ns=ts_ns, value_num=value_num, value_txt=value_txt, quality=quality)
            s.add(smp)
            s.commit()

    def _eval_alarms(self, tag_id: int, vnum: Optional[float], vtxt: Optional[str], now_ns: int) -> None:
        """Evalúa alarmas definidas para el tag y actualiza AlarmEvt.

        Tipos soportados: high, low, bool_true.
        Histeresis por deadband: para high, vuelve a normal cuando v <= thr - deadband;
        para low, cuando v >= thr + deadband.
        """
        with SessionLocal() as s:
            defs = s.execute(select(AlarmDef).where(AlarmDef.tag_id == tag_id, AlarmDef.enable == True)).scalars().all()  # noqa: E712
            for d in defs:
                active_now = False
                if d.type == "high" and d.threshold is not None and vnum is not None:
                    active_now = vnum >= d.threshold
                elif d.type == "low" and d.threshold is not None and vnum is not None:
                    active_now = vnum <= d.threshold
                elif d.type == "bool_true":
                    if vnum is not None:
                        active_now = vnum != 0.0
                    elif vtxt is not None:
                        active_now = vtxt.lower() in {"1", "true", "on"}

                # Buscar evento abierto (active o ack)
                evt = s.execute(
                    select(AlarmEvt)
                    .where(AlarmEvt.def_id == d.id, AlarmEvt.state.in_(["active", "ack"]))
                    .order_by(AlarmEvt.id.desc())
                ).scalars().first()

                if active_now:
                    # Aplicar histeresis cuando ya está activo
                    if evt is None:
                        # Crear nuevo evento activo
                        evt = AlarmEvt(def_id=d.id, ts_active=now_ns, state="active", by="")
                        s.add(evt)
                        s.commit()
                    else:
                        # Ya activo/ack: mantener
                        pass
                else:
                    # No activo: verificar si debemos cerrar con deadband
                    if evt is not None:
                        should_close = True
                        if d.type == "high" and d.threshold is not None and vnum is not None:
                            should_close = vnum <= (d.threshold - float(d.deadband or 0.0))
                        elif d.type == "low" and d.threshold is not None and vnum is not None:
                            should_close = vnum >= (d.threshold + float(d.deadband or 0.0))
                        # bool_true: cierra cuando False
                        if should_close:
                            evt.ts_return = now_ns
                            evt.state = "normal"
                            s.add(evt)
                            s.commit()
