"""Simulador Siemens S7 (python-snap7) con consola interactiva.

Permite arrancar un servidor S7 y modificar áreas desde la consola:

Comandos principales:
  - set DB1.DBD0 12.34 [real|int|uint]
  - set DB1.DBW2 1234 [int|uint]
  - set DB1.DBB0 255
  - set DB1.DBX0.1 1
  - get DB1.DBD0 [real|int|uint]
  - dump DB1 [start] [len]
  - list           # muestra DBs registrados
  - fill DB1 0x00  # pone todo el DB a ese byte
  - help, quit

Argumentos:
  --port 102|1102 ... (por defecto 1102)
  --db DB[:size]    (repetible, por defecto DB1:256)

Nota: Este simulador registra áreas de servidor: DB, PA (Process Inputs), TM, CT.
      Las lecturas de cliente contra M/I/Q no están implementadas por snap7-server,
      pero puedes usar DBs para la mayoría de pruebas de tags.
"""
from __future__ import annotations

import argparse
import logging
import struct
import threading
import time
from typing import Dict, Tuple

try:
    from snap7 import server as _S
    from snap7.server import Server
    if all(hasattr(_S, name) for name in ('srvAreaDB','srvAreaPA','srvAreaTM','srvAreaCT','srvAreaMK')):
        srvAreaDB, srvAreaPA, srvAreaTM, srvAreaCT, srvAreaMK = _S.srvAreaDB, _S.srvAreaPA, _S.srvAreaTM, _S.srvAreaCT, _S.srvAreaMK  # type: ignore
    elif hasattr(_S, 'SrvArea'):
        _SrvArea = getattr(_S, 'SrvArea')  # type: ignore
        srvAreaDB, srvAreaPA, srvAreaTM, srvAreaCT, srvAreaMK = _SrvArea.DB, _SrvArea.PA, _SrvArea.TM, _SrvArea.CT, _SrvArea.MK  # type: ignore
    else:
        _SrvArea = None
        try:
            import snap7.type as _T  # type: ignore
            if hasattr(_T, 'SrvArea'):
                _SrvArea = _T.SrvArea  # type: ignore
        except Exception:
            _SrvArea = None
        if _SrvArea is None:
            try:
                import snap7.types as _TT  # type: ignore
                if hasattr(_TT, 'SrvArea'):
                    _SrvArea = _TT.SrvArea  # type: ignore
                elif all(hasattr(_TT, n) for n in ('srvAreaDB','srvAreaPA','srvAreaTM','srvAreaCT','srvAreaMK')):
                    srvAreaDB, srvAreaPA, srvAreaTM, srvAreaCT, srvAreaMK = _TT.srvAreaDB, _TT.srvAreaPA, _TT.srvAreaTM, _TT.srvAreaCT, _TT.srvAreaMK  # type: ignore
                elif hasattr(_TT, 'Areas'):
                    _SrvArea = _TT.Areas  # type: ignore
            except Exception:
                pass
        if _SrvArea is not None:
            srvAreaDB, srvAreaPA, srvAreaTM, srvAreaCT, srvAreaMK = _SrvArea.DB, _SrvArea.PA, _SrvArea.TM, _SrvArea.CT, _SrvArea.MK  # type: ignore
        elif not all(name in globals() for name in ('srvAreaDB','srvAreaPA','srvAreaTM','srvAreaCT','srvAreaMK')):
            raise ImportError('No se encontraron constantes/enum de áreas del servidor (SrvArea/srvArea*)')
except Exception as e:  # pragma: no cover
    raise SystemExit(f"python-snap7 requerido para el simulador: {e}")
from ctypes import c_uint8


logger = logging.getLogger("plc_sim_cli")


def parse_db_arg(value: str) -> Tuple[int, int]:
    # "DB1:256" o "DB1"
    v = value.strip().upper()
    if not v.startswith("DB"):
        raise argparse.ArgumentTypeError("Formato de DB inválido. Use DBn[:size]")
    parts = v.split(":", 1)
    dbn = int(parts[0][2:])
    size = int(parts[1]) if len(parts) == 2 else 256
    if size <= 0:
        raise argparse.ArgumentTypeError("size debe ser > 0")
    return dbn, size


def parse_addr(addr: str) -> Tuple[int, str, int, int | None]:
    """Devuelve (db_number, kind, offset, bit) para direcciones DB*"""
    p = addr.strip().upper()
    if not p.startswith("DB"):
        raise ValueError("Sólo se soportan direcciones DBn.DB* en este simulador")
    try:
        db_part, field = p.split(".", 1)
        dbn = int(db_part[2:])
        if field.startswith("DBD"):
            return dbn, "DBD", int(field[3:]), None
        if field.startswith("DBW"):
            return dbn, "DBW", int(field[3:]), None
        if field.startswith("DBB"):
            return dbn, "DBB", int(field[3:]), None
        if field.startswith("DBX"):
            off, bit = field[3:].split(".")
            b = int(bit)
            if b < 0 or b > 7:
                raise ValueError("bit debe estar 0..7")
            return dbn, "DBX", int(off), b
    except Exception as e:
        raise ValueError(f"Dirección inválida '{addr}': {e}")
    raise ValueError(f"Formato no soportado: {addr}")


def u8(x: int) -> int:
    return max(0, min(255, int(x)))


def pack_value(kind: str, value: str, vtype: str | None) -> bytes:
    t = (vtype or "").lower().strip()
    if kind == "DBX":
        # handled aparte
        return b""
    if kind == "DBB":
        return bytes([u8(int(float(value)))])
    if kind == "DBW":
        if t in ("uint", "u16"):
            return int(value).to_bytes(2, "big", signed=False)
        return int(value).to_bytes(2, "big", signed=True)
    if kind == "DBD":
        if t in ("real", "float") or ("." in value):
            return struct.pack(">f", float(value))
        if t in ("uint", "udint", "u32"):
            return int(value).to_bytes(4, "big", signed=False)
        return int(value).to_bytes(4, "big", signed=True)
    raise ValueError("Tipo no soportado")


def unpack_value(kind: str, data: bytes, vtype: str | None) -> str:
    t = (vtype or "").lower().strip()
    if kind == "DBB":
        return str(data[0])
    if kind == "DBW":
        val = int.from_bytes(data[:2], "big", signed=(t not in ("uint", "u16")))
        return str(val)
    if kind == "DBD":
        if t in ("real", "float"):
            return str(struct.unpack(">f", data[:4])[0])
        val = int.from_bytes(data[:4], "big", signed=(t not in ("uint", "udint", "u32")))
        return str(val)
    if kind == "DBX":
        return str(data[0])
    return data.hex()


def console_loop(db_map: Dict[int, object]) -> None:
    print("Escribe 'help' para ayuda. Ctrl+C o 'quit' para salir.")
    while True:
        try:
            line = input("s7> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        parts = line.split()
        cmd = parts[0].lower()
        try:
            if cmd in ("quit", "exit"):
                break
            if cmd in ("help", "h", "?"):
                print("Comandos: set|get|dump|list|fill|help|quit")
                print("  set DB1.DBD0 12.34 [real|int|uint]")
                print("  get DB1.DBD0 [real|int|uint]")
                print("  dump DB1 [start] [len]")
                print("  fill DB1 0x00")
                continue
            if cmd == "list":
                for dbn, area in sorted(db_map.items()):
                    size = len(area)
                    print(f"DB{dbn}: {size} bytes")
                continue
            if cmd == "fill":
                if len(parts) < 3:
                    print("Uso: fill DBn 0xVV"); continue
                dbn = int(parts[1].upper().replace("DB", ""))
                val = int(parts[2], 16) if parts[2].startswith("0x") else int(parts[2])
                area = db_map.get(dbn)
                if area is None:
                    print("DB no registrado"); continue
                for i in range(len(area)):
                    area[i] = u8(val)
                print(f"DB{dbn} rellenado con 0x{u8(val):02X}")
                continue
            if cmd == "dump":
                if len(parts) < 2:
                    print("Uso: dump DBn [start] [len]"); continue
                dbn = int(parts[1].upper().replace("DB", ""))
                start = int(parts[2]) if len(parts) > 2 else 0
                length = int(parts[3]) if len(parts) > 3 else 64
                area = db_map.get(dbn)
                if area is None:
                    print("DB no registrado"); continue
                data = bytes(area[start:start+length])
                # Imprimir en hexdump simple
                for i in range(0, len(data), 16):
                    chunk = data[i:i+16]
                    hexs = " ".join(f"{b:02X}" for b in chunk)
                    print(f"{start+i:04X}: {hexs}")
                continue
            if cmd == "set":
                if len(parts) < 3:
                    print("Uso: set <addr> <valor> [tipo]"); continue
                addr = parts[1]
                value = parts[2]
                vtype = parts[3] if len(parts) > 3 else None
                dbn, kind, off, bit = parse_addr(addr)
                area = db_map.get(dbn)
                if area is None:
                    print("DB no registrado"); continue
                if kind == "DBX":
                    b = area[off]
                    if int(float(value)):
                        b = b | (1 << bit)
                    else:
                        b = b & ~(1 << bit)
                    area[off] = u8(b)
                else:
                    blob = pack_value(kind, value, vtype)
                    for i, by in enumerate(blob):
                        area[off + i] = by
                print("OK")
                continue
            if cmd == "get":
                if len(parts) < 2:
                    print("Uso: get <addr> [tipo]"); continue
                addr = parts[1]
                vtype = parts[2] if len(parts) > 2 else None
                dbn, kind, off, bit = parse_addr(addr)
                area = db_map.get(dbn)
                if area is None:
                    print("DB no registrado"); continue
                if kind == "DBX":
                    v = (area[off] >> (bit or 0)) & 1
                    print(v)
                else:
                    size = 1 if kind == "DBB" else (2 if kind == "DBW" else 4)
                    data = bytes(area[off:off+size])
                    print(unpack_value(kind, data, vtype))
                continue
            print("Comando no reconocido. Escribe 'help'.")
        except Exception as e:  # pragma: no cover
            print("Error:", e)


def main() -> None:
    ap = argparse.ArgumentParser(description="Simulador S7 interactivo (snap7-server)")
    ap.add_argument("--port", type=int, default=1102, help="Puerto TCP para el servidor (102 requiere root)")
    ap.add_argument("--db", action="append", type=parse_db_arg, help="Registrar DBn[:size] (repetible)")
    ap.add_argument("--log", default="INFO", help="Nivel de log: DEBUG/INFO/WARN")
    args = ap.parse_args()

    logging.basicConfig(level=getattr(logging, args.log.upper(), logging.INFO))

    # Preparar servidor y áreas
    srv = Server(log=False)

    db_map: Dict[int, object] = {}

    def make_area(size: int):
        return (c_uint8 * size)()

    # Registrar DBs
    db_defs = args.db or [(1, 256)]
    for dbn, size in db_defs:
        arr = make_area(size)
        srv.register_area(srvAreaDB, dbn, arr)
        db_map[dbn] = arr

    # Registrar áreas adicionales (opcionales)
    pa = make_area(256)
    tm = make_area(256)
    ct = make_area(256)
    mk = make_area(256)
    srv.register_area(srvAreaPA, 1, pa)
    srv.register_area(srvAreaTM, 1, tm)
    srv.register_area(srvAreaCT, 1, ct)
    try:
        srv.register_area(srvAreaMK, 1, mk)
    except Exception:
        pass

    # Hilo para eventos del server (no imprescindible)
    def events_loop():
        while True:
            try:
                ev = srv.pick_event()
                if ev:
                    logger.debug("EVENT: %s", srv.event_text(ev))
                time.sleep(0.2)
            except Exception:
                break

    th = threading.Thread(target=events_loop, daemon=True)
    th.start()

    try:
        # Compatibilidad de firmas: usar posicional
        srv.start(args.port)
        print("==================================================")
        print(f"  S7 PLC SIM (CLI) en 0.0.0.0:{args.port}")
        for dbn, area in sorted(db_map.items()):
            print(f"  DB{dbn} registrado, tamaño {len(area)} bytes")
        print("  Comandos: help | set | get | dump | list | fill | quit")
        print("==================================================")
        console_loop(db_map)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            srv.stop()
            srv.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    main()
