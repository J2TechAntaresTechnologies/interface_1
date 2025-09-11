"""
Simulador S7 visual (GUI ligera con Tkinter) para pruebas locales.

Características:
- Servidor snap7 embebido (DB0 y DB1, 256 bytes por defecto)
- Edición rápida de MW0/MW2/MW4/MW6 (Merker Words) con opción de espejado a DB0
- Editor de direcciones DB (DB0/DB1): leer/escribir (DBB/DBW/DBD) en int/uint/real

Limitaciones:
- python-snap7 server no expone área M (Merker) a clientes; por ello, MWx puede opcionalmente
  espejarse a DB0.DBWx para que los clientes lean esos valores vía DB0.

Uso:
  $ ./bin/python app_v1/src_examples/plc_simulator_gui.py --port 1102

Requiere: python-snap7 y Tkinter (estándar en CPython).
"""
from __future__ import annotations

import argparse
import struct
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Dict, Tuple, Optional

try:
    from snap7 import server as _S
    from snap7.server import Server
    # Detección robusta de constantes/enum de áreas del servidor
    if all(hasattr(_S, name) for name in ('srvAreaDB','srvAreaPA','srvAreaTM','srvAreaCT','srvAreaMK')):
        # Preferir constantes enteras (ctypes-friendly)
        srvAreaDB, srvAreaPA, srvAreaTM, srvAreaCT, srvAreaMK = _S.srvAreaDB, _S.srvAreaPA, _S.srvAreaTM, _S.srvAreaCT, _S.srvAreaMK  # type: ignore
    elif hasattr(_S, 'SrvArea'):
        _SrvArea = getattr(_S, 'SrvArea')  # enum
        srvAreaDB, srvAreaPA, srvAreaTM, srvAreaCT, srvAreaMK = _SrvArea.DB, _SrvArea.PA, _SrvArea.TM, _SrvArea.CT, _SrvArea.MK  # type: ignore
    else:
        # Probar en snap7.type / snap7.types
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
            raise ImportError('No se encontraron constantes/enum de áreas del servidor (SrvArea/srvArea* MK)')
except Exception as e:  # pragma: no cover
    raise SystemExit(f"python-snap7 requerido: {e}")
from ctypes import c_uint8  # Fallback robusto para áreas de bytes


def u8(x: int) -> int:
    return max(0, min(255, int(x)))


def pack_value(kind: str, value: str, vtype: str | None) -> bytes:
    t = (vtype or "").lower().strip()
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
    raise ValueError("Tipo no soportado (use DBB/DBW/DBD)")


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
    return data.hex()


class S7ServerThread:
    def __init__(self, port: int = 1102, db_size: int = 256) -> None:
        self.port = int(port)
        self.db_size = int(db_size)
        self._srv: Optional[Server] = None
        self._th: Optional[threading.Thread] = None
        self.running = False
        self.db_map: Dict[int, object] = {}
        self.m_ptr: Optional[object] = None  # puntero al área M registrada en el server

    def _make_area(self, size: int):
        # Algunas versiones de python-snap7 no exponen WordLen.Byte.ctype.
        # Usamos c_uint8 (equivalente) para garantizar compatibilidad.
        return (c_uint8 * size)()

    def start(self) -> None:
        if self.running:
            return
        self._srv = Server(log=False)
        # DB0 y DB1
        db0 = self._make_area(self.db_size)
        db1 = self._make_area(self.db_size)
        self._srv.register_area(srvAreaDB, 0, db0)
        self._srv.register_area(srvAreaDB, 1, db1)
        # Áreas adicionales opcionales
        pa = self._make_area(self.db_size)
        tm = self._make_area(self.db_size)
        ct = self._make_area(self.db_size)
        mk = self._make_area(self.db_size)
        try:
            self._srv.register_area(srvAreaPA, 1, pa)
            self._srv.register_area(srvAreaTM, 1, tm)
            self._srv.register_area(srvAreaCT, 1, ct)
            # Registrar Merkers (M) si la lib lo soporta
            try:
                self._srv.register_area(srvAreaMK, 1, mk)
                self.m_ptr = mk
            except Exception:
                self.m_ptr = None
        except Exception:
            pass
        self.db_map = {0: db0, 1: db1}

        def loop():
            try:
                # Compatibilidad: usar argumento posicional para admitir tcpport/tcp_port
                self._srv.start(self.port)
                self.running = True
                while self.running:
                    try:
                        self._srv.pick_event()  # consumir eventos (opcional)
                    except Exception:
                        pass
                    time.sleep(0.2)
            finally:
                try:
                    self._srv.stop()
                    self._srv.destroy()
                except Exception:
                    pass
                self.running = False

        self._th = threading.Thread(target=loop, daemon=True)
        self._th.start()

    def stop(self) -> None:
        self.running = False
        if self._th:
            self._th.join(timeout=1.5)
        self._th = None
        self._srv = None

    # Acceso simple a DB en memoria
    def write_db(self, dbn: int, offset: int, blob: bytes) -> None:
        area = self.db_map.get(dbn)
        if area is None:
            raise ValueError("DB no registrada")
        if offset < 0 or offset + len(blob) > self.db_size:
            raise ValueError("Rango fuera de DB")
        for i, b in enumerate(blob):
            area[offset + i] = u8(b)

    def read_db(self, dbn: int, offset: int, length: int) -> bytes:
        area = self.db_map.get(dbn)
        if area is None:
            raise ValueError("DB no registrada")
        if offset < 0 or offset + length > self.db_size:
            raise ValueError("Rango fuera de DB")
        return bytes(area[offset : offset + length])


class App(tk.Tk):
    def __init__(self, port: int) -> None:
        super().__init__()
        self.title("S7 PLC Sim GUI")
        self.geometry("720x520")
        self.resizable(True, True)

        self.server = S7ServerThread(port=port)
        # M area local (no expuesta a clientes): 16 bytes
        self.m_area = bytearray(16)
        self.mirror_m_to_db0 = tk.BooleanVar(value=True)

        self._build_ui()
        self._update_status_loop()

    def _build_ui(self) -> None:
        pad = {"padx": 8, "pady": 6}

        frm_top = ttk.LabelFrame(self, text="Servidor")
        frm_top.pack(fill=tk.X, **pad)
        ttk.Label(frm_top, text="Puerto:").pack(side=tk.LEFT)
        self.port_var = tk.StringVar(value=str(self.server.port))
        ttk.Entry(frm_top, textvariable=self.port_var, width=8).pack(side=tk.LEFT, padx=6)
        self.btn_start = ttk.Button(frm_top, text="Iniciar", command=self.on_start)
        self.btn_start.pack(side=tk.LEFT)
        self.btn_stop = ttk.Button(frm_top, text="Detener", command=self.on_stop, state=tk.DISABLED)
        self.btn_stop.pack(side=tk.LEFT, padx=6)
        self.lbl_status = ttk.Label(frm_top, text="Detenido")
        self.lbl_status.pack(side=tk.LEFT, padx=12)
        ttk.Checkbutton(frm_top, text="Espejar MWx → DB0.DBWx", variable=self.mirror_m_to_db0).pack(side=tk.RIGHT)

        # Sección M (Merker)
        frm_m = ttk.LabelFrame(self, text="Merker (M) — sólo GUI")
        frm_m.pack(fill=tk.X, **pad)
        self._build_m_row(frm_m, "MW0", 0)
        self._build_m_row(frm_m, "MW2", 2)
        self._build_m_row(frm_m, "MW4", 4)
        self._build_m_row(frm_m, "MW6", 6)

        # Sección DB editor
        frm_db = ttk.LabelFrame(self, text="DB Editor (DB0 / DB1)")
        frm_db.pack(fill=tk.BOTH, expand=True, **pad)

        row = ttk.Frame(frm_db)
        row.pack(fill=tk.X, **pad)
        ttk.Label(row, text="DB:").pack(side=tk.LEFT)
        self.db_sel = tk.StringVar(value="0")
        ttk.Combobox(row, textvariable=self.db_sel, values=["0", "1"], width=4, state="readonly").pack(side=tk.LEFT, padx=6)
        ttk.Label(row, text="Tipo:").pack(side=tk.LEFT)
        self.kind_sel = tk.StringVar(value="DBW")
        ttk.Combobox(row, textvariable=self.kind_sel, values=["DBB", "DBW", "DBD"], width=6, state="readonly").pack(side=tk.LEFT, padx=6)
        ttk.Label(row, text="Offset:").pack(side=tk.LEFT)
        self.off_var = tk.StringVar(value="0")
        ttk.Entry(row, textvariable=self.off_var, width=8).pack(side=tk.LEFT, padx=6)
        ttk.Label(row, text="Tipo valor:").pack(side=tk.LEFT)
        self.vtype_sel = tk.StringVar(value="int")
        ttk.Combobox(row, textvariable=self.vtype_sel, values=["int", "uint", "real"], width=8, state="readonly").pack(side=tk.LEFT, padx=6)
        ttk.Label(row, text="Valor:").pack(side=tk.LEFT)
        self.val_var = tk.StringVar(value="0")
        ttk.Entry(row, textvariable=self.val_var, width=14).pack(side=tk.LEFT, padx=6)
        ttk.Button(row, text="Escribir", command=self.on_db_write).pack(side=tk.LEFT, padx=4)
        ttk.Button(row, text="Leer", command=self.on_db_read).pack(side=tk.LEFT, padx=4)

        self.out_txt = tk.Text(frm_db, height=12)
        self.out_txt.pack(fill=tk.BOTH, expand=True, **pad)
        self._log("Listo. Inicia el servidor para aceptar clientes.")

    def _build_m_row(self, parent: tk.Widget, label: str, offset: int) -> None:
        row = ttk.Frame(parent)
        row.pack(fill=tk.X, padx=6, pady=2)
        ttk.Label(row, text=label, width=6).pack(side=tk.LEFT)
        var = tk.StringVar(value="0")
        ent = ttk.Entry(row, textvariable=var, width=10)
        ent.pack(side=tk.LEFT)
        tsel = tk.StringVar(value="int")
        ttk.Combobox(row, textvariable=tsel, values=["int", "uint"], width=6, state="readonly").pack(side=tk.LEFT, padx=6)
        ttk.Button(row, text="Aplicar", command=lambda: self._apply_mw(offset, var.get(), tsel.get())).pack(side=tk.LEFT, padx=4)
        ttk.Button(row, text="Leer", command=lambda: self._read_mw(offset, tsel.get(), var)).pack(side=tk.LEFT, padx=4)

    def on_start(self) -> None:
        try:
            port = int(self.port_var.get())
            self.server.port = port
            self.server.start()
            self.btn_start.config(state=tk.DISABLED)
            self.btn_stop.config(state=tk.NORMAL)
            self._log(f"Servidor iniciado en 0.0.0.0:{port} (DB0/DB1 registrados)")
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo iniciar: {e}")

    def on_stop(self) -> None:
        try:
            self.server.stop()
            self.btn_start.config(state=tk.NORMAL)
            self.btn_stop.config(state=tk.DISABLED)
            self._log("Servidor detenido")
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo detener: {e}")

    def _apply_mw(self, off: int, value: str, vtype: str) -> None:
        try:
            # Guardar en Merker local
            iv = int(float(value))
            if vtype == "uint":
                iv = iv & 0xFFFF
            blob = int(iv).to_bytes(2, "big", signed=(vtype != "uint"))
            self.m_area[off:off+2] = blob
            # Intentar escribir también al área M del servidor (si está registrada)
            if self.server.running and getattr(self.server, 'm_ptr', None) is not None:
                try:
                    for i, b in enumerate(blob):
                        self.server.m_ptr[off + i] = u8(b)  # type: ignore
                except Exception:
                    pass
            self._log(f"MW{off}: {iv} ({vtype})")
            # Espejo opcional a DB0.DBW{off}
            if self.mirror_m_to_db0.get() and self.server.running:
                self.server.write_db(0, off, blob)
                self._log(f"→ Espejado a DB0.DBW{off}")
        except Exception as e:
            messagebox.showerror("Error", f"MW{off}: {e}")

    def _read_mw(self, off: int, vtype: str, target_var: tk.StringVar) -> None:
        try:
            data = bytes(self.m_area[off:off+2])
            if vtype == "uint":
                val = int.from_bytes(data, "big", signed=False)
            else:
                val = int.from_bytes(data, "big", signed=True)
            target_var.set(str(val))
        except Exception as e:
            messagebox.showerror("Error", f"MW{off}: {e}")

    def on_db_write(self) -> None:
        try:
            dbn = int(self.db_sel.get())
            kind = self.kind_sel.get()
            off = int(self.off_var.get())
            vtype = self.vtype_sel.get()
            val = self.val_var.get()
            blob = pack_value(kind, val, vtype)
            if not self.server.running:
                raise RuntimeError("Servidor no iniciado")
            self.server.write_db(dbn, off, blob)
            self._log(f"WRITE DB{dbn}.{kind}{off}: {val} ({vtype})")
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def on_db_read(self) -> None:
        try:
            dbn = int(self.db_sel.get())
            kind = self.kind_sel.get()
            off = int(self.off_var.get())
            vtype = self.vtype_sel.get()
            ln = 1 if kind == "DBB" else (2 if kind == "DBW" else 4)
            if not self.server.running:
                raise RuntimeError("Servidor no iniciado")
            data = self.server.read_db(dbn, off, ln)
            got = unpack_value(kind, data, vtype)
            self._log(f"READ DB{dbn}.{kind}{off} -> {got} ({vtype})")
            self.val_var.set(got)
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def _update_status_loop(self) -> None:
        self.lbl_status.config(text=("En ejecución" if self.server.running else "Detenido"))
        self.after(500, self._update_status_loop)

    def _log(self, msg: str) -> None:
        try:
            self.out_txt.insert(tk.END, msg + "\n")
            self.out_txt.see(tk.END)
        except Exception:
            pass


def main() -> None:
    ap = argparse.ArgumentParser(description="S7 PLC Simulator GUI (Tkinter)")
    ap.add_argument("--port", type=int, default=1102, help="Puerto TCP del servidor (102 requiere privilegios)")
    args = ap.parse_args()
    app = App(port=args.port)
    app.mainloop()


if __name__ == "__main__":
    main()
