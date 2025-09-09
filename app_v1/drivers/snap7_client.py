"""Cliente básico para Siemens S7 usando python-snap7.

Este módulo deja definida la interfaz mínima que usará el motor de tags.
Implementación intencionalmente mínima (MVP) y preparada para extender.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

try:
    import snap7
    from snap7 import client as s7client
except Exception:  # paquete opcional en entornos sin PLC
    snap7 = None
    s7client = None


@dataclass
class S7Config:
    host: str = "127.0.0.1"
    rack: int = 0
    slot: int = 1
    tcp_port: int = 102


class S7Client:
    def __init__(self, cfg: Optional[S7Config] = None) -> None:
        self.cfg = cfg or S7Config()
        self._cli = None

    def connect(self) -> None:
        if s7client is None:
            raise RuntimeError("python-snap7 no disponible")
        self._cli = s7client.Client()
        # Nota: snap7 usa puerto 102 por defecto; si se requiere un puerto distinto,
        # usar set_connection_params y luego connect().
        try:
            # set_connection_params(address: bytes, tcpport: int, rack: int, slot: int)
            self._cli.set_connection_params(self.cfg.host.encode("utf-8"), self.cfg.tcp_port, self.cfg.rack, self.cfg.slot)
            self._cli.connect()
        except Exception:
            # Fallback a connect estándar (puerto 102) si set_connection_params falla
            self._cli.connect(self.cfg.host, self.cfg.rack, self.cfg.slot)

    def disconnect(self) -> None:
        if self._cli:
            self._cli.disconnect()
            self._cli = None

    def db_read(self, db_number: int, start: int, size: int) -> bytes:
        if not self._cli:
            raise RuntimeError("Cliente no conectado")
        return self._cli.db_read(db_number, start, size)
