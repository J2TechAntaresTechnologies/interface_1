"""Simulador Siemens S7 (snap7-server) con menú interactivo.

Objetivo: ofrecer una interfaz de opciones desde consola para que el usuario
seleccione DB y escriba/lea valores (WORD, BYTE, DINT/REAL, BOOL), además de
acciones útiles (dump, fill, rampas).

Uso:
  python app_v1/src_examples/plc_simulator_menu.py --port 1102 --db DB1:256 --db DB2:128

Opciones del menú (numeradas):
  1) Listar DBs
  2) Seleccionar DB activo
  3) Set valor (BYTE/WORD/DWORD/REAL/BOOL)
  4) Get valor (BYTE/WORD/DWORD/REAL/BOOL)
  5) Dump (hexdump del DB activo)
  6) Fill (rellenar DB con un byte)
  7) Iniciar rampa periódica
  8) Detener todas las rampas
  9) Agregar nuevo DB (en caliente)
  0) Salir
"""
from __future__ import annotations

import argparse
import logging
import struct
import threading
import time
from dataclasses import dataclass
from typing import Dict, Optional

try:
    from snap7.server import Server
    try:
        from snap7.server import srvAreaDB, srvAreaPA, srvAreaTM, srvAreaCT, WordLen
    except Exception:
        from snap7.types import WordLen  # type: ignore
        srvAreaDB, srvAreaPA, srvAreaTM, srvAreaCT = 0, 1, 2, 3  # type: ignore
except Exception as e:  # pragma: no cover
    raise SystemExit(f"python-snap7 requerido para el simulador: {e}")


logger = logging.getLogger("plc_sim_menu")


def parse_db_arg(v: str) -> tuple[int, int]:
    s = v.strip().upper()
    if not s.startswith("DB"):
        raise argparse.ArgumentTypeError("Use formato DBn[:size]")
    parts = s.split(":", 1)
    dbn = int(parts[0][2:])
    size = int(parts[1]) if len(parts) == 2 else 256
    if size <= 0:
        raise argparse.ArgumentTypeError("size debe ser > 0")
    return dbn, size


def clamp_byte(x: int) -> int:
    return max(0, min(255, int(x)))


def pack(kind: str, value: float | int | bool) -> bytes:
    k = kind.upper()
    if k == "BYTE":
        return bytes([clamp_byte(int(value))])
    if k == "WORD":
        return int(value).to_bytes(2, "big", signed=True)
    if k == "DWORD":
        return int(value).to_bytes(4, "big", signed=True)
    if k == "REAL":
        return struct.pack(">f", float(value))
    if k == "BOOL":
        return bytes([1 if bool(value) else 0])
    raise ValueError("kind no soportado")


def unpack(kind: str, data: bytes) -> str:
    k = kind.upper()
    if k == "BYTE":
        return str(data[0])
    if k == "WORD":
        return str(int.from_bytes(data[:2], "big", signed=True))
    if k == "DWORD":
        return str(int.from_bytes(data[:4], "big", signed=True))
    if k == "REAL":
        return str(struct.unpack(">f", data[:4])[0])
    if k == "BOOL":
        return "1" if (data[0] & 1) else "0"
    return data.hex()


def make_area(size: int):
    return (WordLen.Byte.ctype * size)()


@dataclass
class Ramp:
    dbn: int
    kind: str  # BYTE/WORD/DWORD/REAL/BOOL
    offset: int
    period_ms: int = 500
    start: float = 0.0
    end: float = 100.0
    step: float = 1.0
    _stop: threading.Event = threading.Event()

    def run(self, area) -> None:
        value = self.start
        direction = 1.0
        size = len(area)
        sz = {"BYTE": 1, "WORD": 2, "DWORD": 4, "REAL": 4, "BOOL": 1}[self.kind.upper()]
        while not self._stop.is_set():
            # Escribir
            if self.offset + sz <= size:
                blob = pack(self.kind, value if self.kind != "BOOL" else (value >= 0.5))
                for i, by in enumerate(blob):
                    area[self.offset + i] = by
            # Actualizar rampa
            value += self.step * direction
            if value >= self.end:
                value = self.end; direction = -1.0
            elif value <= self.start:
                value = self.start; direction = 1.0
            time.sleep(max(0.01, self.period_ms / 1000.0))

    def stop(self) -> None:
        self._stop.set()


class Menu:
    def __init__(self, db_map: Dict[int, object]) -> None:
        self.db_map = db_map
        self.active_db: Optional[int] = next(iter(db_map)) if db_map else None
        self._ramps: list[tuple[Ramp, threading.Thread]] = []

    def _input_int(self, prompt: str, default: Optional[int] = None) -> int:
        while True:
            s = input(f"{prompt}{' ['+str(default)+']' if default is not None else ''}: ").strip()
            if not s and default is not None:
                return default
            try:
                return int(s)
            except Exception:
                print("Ingrese un entero válido.")

    def _input_float(self, prompt: str, default: Optional[float] = None) -> float:
        while True:
            s = input(f"{prompt}{' ['+str(default)+']' if default is not None else ''}: ").strip()
            if not s and default is not None:
                return float(default)
            try:
                return float(s)
            except Exception:
                print("Ingrese un número válido.")

    def list_dbs(self) -> None:
        if not self.db_map:
            print("(sin DBs)"); return
        print("DBs registrados:")
        for dbn in sorted(self.db_map):
            print(f"  DB{dbn}  (size={len(self.db_map[dbn])} bytes)")
        print(f"DB activo: {'DB'+str(self.active_db) if self.active_db is not None else '(ninguno)'}")

    def select_db(self) -> None:
        if not self.db_map:
            print("Primero agregue un DB (opción 9)"); return
        dbn = self._input_int("Ingrese DB (número)", default=self.active_db)
        if dbn not in self.db_map:
            print("DB no existe"); return
        self.active_db = dbn
        print(f"DB activo -> DB{dbn}")

    def _ensure_active(self) -> Optional[tuple[int, object]]:
        if self.active_db is None or self.active_db not in self.db_map:
            print("Seleccione primero un DB (opción 2)")
            return None
        return self.active_db, self.db_map[self.active_db]

    def set_value(self) -> None:
        ctx = self._ensure_active()
        if not ctx: return
        dbn, area = ctx
        kind = input("Tipo (BYTE/WORD/DWORD/REAL/BOOL) [WORD]: ").strip().upper() or "WORD"
        if kind not in {"BYTE","WORD","DWORD","REAL","BOOL"}:
            print("Tipo no soportado"); return
        off = self._input_int("Offset (byte)", default=0)
        if kind == "BOOL":
            bit = self._input_int("Bit (0..7)", default=0)
        val = self._input_float("Valor" if kind != "BOOL" else "Valor (0/1)", default=1.0)
        # Escribir
        if kind == "BOOL":
            b = area[off]
            if int(val): b |= (1 << bit)
            else: b &= ~(1 << bit)
            area[off] = clamp_byte(b)
        else:
            blob = pack(kind, val)
            if off + len(blob) > len(area):
                print("Fuera de rango"); return
            for i, by in enumerate(blob):
                area[off + i] = by
        print(f"OK: DB{dbn}.{kind}@{off}")

    def get_value(self) -> None:
        ctx = self._ensure_active()
        if not ctx: return
        _, area = ctx
        kind = input("Tipo (BYTE/WORD/DWORD/REAL/BOOL) [WORD]: ").strip().upper() or "WORD"
        off = self._input_int("Offset (byte)", default=0)
        bit = 0
        size = {"BYTE":1, "WORD":2, "DWORD":4, "REAL":4, "BOOL":1}.get(kind, 2)
        if kind == "BOOL":
            bit = self._input_int("Bit (0..7)", default=0)
            v = (area[off] >> bit) & 1
            print(v)
        else:
            if off + size > len(area):
                print("Fuera de rango"); return
            data = bytes(area[off:off+size])
            print(unpack(kind, data))

    def dump(self) -> None:
        ctx = self._ensure_active()
        if not ctx: return
        dbn, area = ctx
        start = self._input_int("Inicio (byte)", default=0)
        length = self._input_int("Longitud (bytes)", default=64)
        data = bytes(area[start:start+length])
        for i in range(0, len(data), 16):
            chunk = data[i:i+16]
            hexs = " ".join(f"{b:02X}" for b in chunk)
            print(f"{start+i:04X}: {hexs}")

    def fill(self) -> None:
        ctx = self._ensure_active()
        if not ctx: return
        dbn, area = ctx
        s = input("Byte (decimal o 0xNN) [0x00]: ").strip() or "0x00"
        val = int(s, 16) if s.lower().startswith("0x") else int(s)
        for i in range(len(area)):
            area[i] = clamp_byte(val)
        print(f"DB{dbn} rellenado con 0x{clamp_byte(val):02X}")

    def start_ramp(self) -> None:
        ctx = self._ensure_active()
        if not ctx: return
        dbn, area = ctx
        kind = input("Tipo (BYTE/WORD/DWORD/REAL/BOOL) [REAL]: ").strip().upper() or "REAL"
        off = self._input_int("Offset (byte)", default=0)
        period_ms = self._input_int("Periodo (ms)", default=500)
        start = self._input_float("Inicio", default=0.0)
        end = self._input_float("Fin", default=100.0)
        step = self._input_float("Paso", default=1.0)
        r = Ramp(dbn=dbn, kind=kind, offset=off, period_ms=period_ms, start=start, end=end, step=step)
        th = threading.Thread(target=r.run, args=(area,), daemon=True)
        self._ramps.append((r, th))
        th.start()
        print("Rampa iniciada")

    def stop_ramps(self) -> None:
        for r, _ in list(self._ramps):
            r.stop()
        self._ramps.clear()
        print("Rampas detenidas")

    def add_db(self) -> None:
        s = input("Nuevo DB (formato DBn[:size]), ej. DB3:128: ").strip().upper()
        if not s:
            return
        try:
            dbn, size = parse_db_arg(s)
        except Exception as e:
            print("Error:", e); return
        if dbn in self.db_map:
            print("El DB ya existe"); return
        arr = make_area(size)
        self.db_map[dbn] = arr
        print(f"DB{dbn} agregado (size={size})")

    def loop(self) -> None:
        print("Menú interactivo — Simulador S7")
        print("Use números para seleccionar opciones. Ctrl+C para salir.")
        while True:
            try:
                print("\n[1] Listar DBs  [2] Seleccionar DB  [3] Set valor  [4] Get valor  [5] Dump  [6] Fill  [7] Start ramp  [8] Stop ramps  [9] Agregar DB  [0] Salir")
                op = input("> ").strip()
                if op == "1": self.list_dbs(); continue
                if op == "2": self.select_db(); continue
                if op == "3": self.set_value(); continue
                if op == "4": self.get_value(); continue
                if op == "5": self.dump(); continue
                if op == "6": self.fill(); continue
                if op == "7": self.start_ramp(); continue
                if op == "8": self.stop_ramps(); continue
                if op == "9": self.add_db(); continue
                if op == "0": break
                print("Opción inválida")
            except (EOFError, KeyboardInterrupt):
                break


def main() -> None:
    ap = argparse.ArgumentParser(description="Simulador S7 con menú (snap7-server)")
    ap.add_argument("--port", type=int, default=1102, help="Puerto TCP del servidor (102 requiere root)")
    ap.add_argument("--db", action="append", type=parse_db_arg, help="Registrar DBn[:size] (repetible)")
    ap.add_argument("--log", default="INFO", help="Nivel de log")
    args = ap.parse_args()

    logging.basicConfig(level=getattr(logging, args.log.upper(), logging.INFO))

    srv = Server(log=False)

    def area(size: int):
        return (WordLen.Byte.ctype * size)()

    db_map: Dict[int, object] = {}
    for dbn, size in (args.db or [(1, 256)]):
        arr = area(size)
        srv.register_area(srvAreaDB, dbn, arr)
        db_map[dbn] = arr
    # áreas adicionales
    pa = area(256); tm = area(256); ct = area(256)
    srv.register_area(srvAreaPA, 1, pa)
    srv.register_area(srvAreaTM, 1, tm)
    srv.register_area(srvAreaCT, 1, ct)

    # Hilo de eventos (debug)
    stop_ev = threading.Event()
    def ev_loop():
        while not stop_ev.is_set():
            try:
                ev = srv.pick_event()
                if ev: logger.debug("EVENT: %s", srv.event_text(ev))
                time.sleep(0.2)
            except Exception:
                break
    th = threading.Thread(target=ev_loop, daemon=True)
    th.start()

    try:
        srv.start(tcp_port=args.port)
        print("========================================")
        print(f" S7 SIM (menú) escuchando en 0.0.0.0:{args.port}")
        for dbn, arr in sorted(db_map.items()):
            print(f"  DB{dbn} size={len(arr)} bytes")
        print("========================================")
        Menu(db_map).loop()
    except KeyboardInterrupt:
        pass
    finally:
        stop_ev.set()
        try:
            srv.stop(); srv.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    main()
