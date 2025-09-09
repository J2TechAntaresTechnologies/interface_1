# Manual de aprendizaje — Desarrollo de la App

Última actualización: 2025-09-09

Ruta sugerida (hands-on, incremental):

## 1) Entorno y dependencias

```bash
python3.10 -m venv .
source bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

Estructura recomendada del proyecto:

```
app_v1/
  api/
  core/
  drivers/
  vision/
docs/
```

## 2) FastAPI básico + WebSocket

Archivo: `app_v1/api/server.py`

```python
from fastapi import FastAPI, WebSocket

app = FastAPI(title="SCADA Ligero")

@app.get("/health")
def health():
    return {"ok": True}

@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    await ws.send_json({"hello": "world"})
    await ws.close()
```

Probar:

```bash
uvicorn app_v1.api.server:app --reload --port 8000
```

## 3) SQLite + SQLAlchemy (modelo simple)

Archivo: `app_v1/core/db.py`

```python
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase

engine = create_engine("sqlite:///./scada.db", future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

class Base(DeclarativeBase):
    pass
```

Archivo: `app_v1/core/models.py`

```python
from sqlalchemy import Integer, String, Float, BigInteger, Boolean, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base

class Tag(Base):
    __tablename__ = "tag"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True)
    path: Mapped[str] = mapped_column(String)
    datatype: Mapped[str] = mapped_column(String)
    scan_ms: Mapped[int] = mapped_column(Integer, default=500)
    deadband: Mapped[float] = mapped_column(Float, default=0.0)
    enable: Mapped[bool] = mapped_column(Boolean, default=True)

class Sample(Base):
    __tablename__ = "sample"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tag_id: Mapped[int] = mapped_column(ForeignKey("tag.id"))
    ts_ns: Mapped[int] = mapped_column(BigInteger)
    value_num: Mapped[float] = mapped_column(Float, nullable=True)
    value_txt: Mapped[str] = mapped_column(String, nullable=True)
    quality: Mapped[int] = mapped_column(Integer, default=192)  # Good=192
```

Crear tablas temporalmente:

```python
from app_v1.core.db import engine
from app_v1.core.models import Base
Base.metadata.create_all(engine)
```

## 4) PLC Siemens con `python-snap7`

Lectura básica de un bloque de datos (DB1, bytes 0..3, entero de 32 bits):

```python
import snap7
from snap7.util import get_int

client = snap7.client.Client()
client.connect("127.0.0.1", 0, 1)  # host, rack, slot
data = client.db_read(1, 0, 4)
value = get_int(data, 0)
print("DB1.DBW0:", value)
client.disconnect()
```

Simulación simple (servidor) — para pruebas locales:

```python
from snap7.server import Server
from snap7.types import Areas
import time

srv = Server()
db1 = bytearray(16)
srv.register_area(Areas.DB, 1, db1)
srv.start()  # arranca servidor en 0.0.0.0:102

for i in range(10):
    db1[0] = i  # variamos un byte
    time.sleep(1)

srv.stop()
srv.destroy()
```

Notas:
- En producción, se configura `host`, `rack`, `slot` del S7-1200 real.
- Para datatypes, usar utilidades `snap7.util` (get_int, get_real, etc.).

Simuladores incluidos (recomendado usar puerto alto, ej. 1102):

```bash
python app_v1/src_examples/plc_simulator_cli.py --port 1102 --db DB1:256
# o bien
python app_v1/src_examples/plc_simulator_menu.py --port 1102 --db DB1:256

# Luego ajusta el cliente PLC para ese puerto:
# en .env o desde la UI: plc_port=1102
```

## 5) Práctica: Patrón (Visión)

La página `/pattern` permite extraer un contorno patrón y comparar en vivo con la webcam.

Pasos:
- Abre `/pattern` y concede permiso a la cámara.
- Activa “Auto” para ver la máscara con los sliders.
- Ajusta parámetros (Canny/Umbral, blur, erode/dilate, α/β, ROI con el mouse).
- Captura el patrón desde la cámara (o cárgalo desde archivo y “Extraer patrón”).
- Selecciona el modo de comparación: “Forma (Hu)” o “Máscara (IoU)”.
- Si lo deseas, habilita “Log CSV” para registrar similitud/bbox/ROI en `scada_vision_log.csv`.
 - Opcional: guarda el patrón (persistencia) y recárgalo más tarde; usa “overlay” y “diff” para diagnósticos (IoU/precision/recall).

Consejos:
- Para IoU alto, usa “Umbral” y mantén el mismo ROI y parámetros con los que capturaste el patrón.
- Para contornos finos, “Canny” funciona, pero puede requerir `dilate` para engrosar bordes.

## 6) EventBus (asyncio) y WebSocket

Bosquejo de bus interno y push a clientes:

```python
import asyncio

event_bus: asyncio.Queue = asyncio.Queue()

async def publisher():
    while True:
        evt = await event_bus.get()
        # reenviar a suscriptores WS
```

## 7) Buenas prácticas

- Deadband/histeresis para reducir ruido y tráfico
- Retries con backoff exponencial en drivers
- Logs con contexto (tag, plc, calidad, latencia)
- Tests con simuladores (snap7 server, cámara virtual)

## 8) Próximos pasos sugeridos

- Ampliar motor de tags (scheduler + deadband)
- Visión: gestionar múltiples patrones y perfiles; export de dataset
- Persistencia de patrones en SQLite ya disponible (guardar/listar/cargar último)
- Métricas y monitoreo (latencia FPS/CPU)

## 9) Práctica: Dashboard y tendencias rápidas

- Entra a `/` y verifica el estado del PLC (WS). Usa “Configuración > PLC” para probar conexión.
- Desde “Últimos valores”, agrega tags a la gráfica. Cambia el rango (1/5/15 min) y observa la precarga de histórico.
- Exporta CSV de un tag con `/api/history.csv?tag_id=...`.
- En “PLC Test” agrega variables (nombre, `path` tipo `DB1.DBD0`, `datatype`) y prueba lecturas/escrituras.
