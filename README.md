# SCADA Web en Python — Guía y Estado

Última actualización: 2025-09-11

Objetivo: Plataforma ligera tipo SCADA/HMI, 100% Python 3.10.12, con:
- Conectividad PLC (inicio: Siemens S7-1200 vía `python-snap7`, simulación incluida)
- Visión por computador (cam USB; patrón de contorno con comparación en vivo)
- UI web (FastAPI + WebSocket), alarmas, historización y auditoría
- Dependencias gratuitas y ligeras; base de datos local `SQLite`

Este repo incluye documentación, requisitos y un MVP funcional.

## Estado actual

- Auth/roles y sesión por cookie (admin/operator/viewer)
- Dashboard, Configuración, Tendencias, Alarmas, Acerca y Patrón (Visión)
- Configuración persistente en `.env` desde la UI
- Tags: CRUD, export CSV
- Alarmas: CRUD, runtime (activación, ACK), conteo en vivo
- Historian: almacenamiento en `sample`, downsampling en consultas, export CSV
- WebSocket: estado PLC, alarmas, curvas simuladas, deltas de tags
- Visión (Patrón): `/pattern` con extracción de contorno (archivo/webcam), previsualización de máscara (sliders/ROI) y comparación por Forma (Hu) o Máscara (IoU), overlay visual y diff métricas (IoU/precision/recall), logging CSV y persistencia básica (guardar/listar/cargar último)

## Quickstart

1) Entorno Python:

```bash
python3.10 -m venv .
source bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

2) Variables de entorno (opcional):

```bash
cp .env.example .env
```

3) Ejecutar API:

```bash
uvicorn app_v1.api.server:app --reload --port 8000
```

4) Login: `admin` / `admin`. Cambia credenciales en Configuración > Usuario.

5) Patrón (Visión): `http://127.0.0.1:8000/pattern`
- Permite cámara, activa “Auto” para previsualizar máscara.
- Ajusta sliders y ROI, captura el patrón desde webcam o cargando archivo.
- Compara en vivo con el patrón y, si quieres, habilita “Log CSV”.
- Opcional: guarda el patrón (persistencia) y vuelve a cargar el último guardado.

## Rutas principales

- Básicas UI: `/health`, `/login`, `/logout`, `/` (Dashboard), `/settings`, `/trends`, `/alarms`, `/about`, `/pattern`
- WebSocket: `/ws` (estado PLC, alarmas, deltas de tags y curvas)
- Navegación: `/api/nav` (filtrada por rol)

### PLC
- Test de conexión/lectura: `GET /api/plc/test?host=&rack=&slot=&port=&path=&size=`
- Lectura simple: `GET /api/plc/read?host=&rack=&slot=&port=&path=&datatype=`
- Lectura por lote: `POST /api/plc/read_batch` (JSON `{ host, rack, slot, port, timeout_ms, items:[{name,path,datatype}] }`)
- Escritura: `POST /api/plc/write` (JSON `{ host, rack, slot, port, path, datatype, value }`) [operator/admin]

Variables de prueba (página “PLC Test”):
- `GET /api/plc_test/vars` — lista actual
- `POST /api/plc_test/vars` — agrega una variable `{name,path,datatype}` [operator/admin]
- `PATCH /api/plc_test/vars/{id}` — actualiza campos [operator/admin]
- `DELETE /api/plc_test/vars/{id}` — elimina [operator/admin]
- `DELETE /api/plc_test/vars` — limpia todas [operator/admin]
- `GET /api/plc_test/vars/export` — exporta JSON
- `POST /api/plc_test/vars/import` — importa JSON [operator/admin]

### Historian y tendencias
- Histórico JSON: `GET /api/history?tag_id=&from_ns=&to_ns=&max_points=`
- Histórico CSV: `GET /api/history.csv?tag_id=&from_ns=&to_ns=&max_points=` (descarga)
- Curvas (config): `GET /api/trends`, `POST /api/trends`, `DELETE /api/trends/{id}`

### Alarmas y tags
- Alarmas: `GET /api/alarms/active_count`, `GET /api/alarms/active`, `POST /api/alarms/{evt_id}/ack`, `POST /api/alarms/ack_all`
- Últimos valores de tags: `GET /api/tags/latest`
- Export tags CSV (desde Settings): `GET /settings/tags/export_csv` [admin]

### Visión (Patrón)
- `GET /api/pattern/status`
- `POST /api/pattern/extract` (form-data `file`) [operator/admin]
- `POST /api/pattern/extract_frame` (JSON `image_b64`) [operator/admin]
- `POST /api/pattern/clear` [operator/admin]
- `POST /api/pattern/compare` (JSON `image_b64`)
- `POST /api/pattern/preview_mask` (JSON `image_b64`)
- `GET /api/pattern/log.csv`
- `POST /api/pattern/overlay` (superposición patrón+frame)
- `POST /api/pattern/diff` (IoU/precision/recall + overlay)
- `POST /api/pattern/save` (guardar patrón actual)
- `GET /api/pattern/list` (listar patrones guardados)
- `POST /api/pattern/load_latest` (cargar último patrón guardado)

## Dashboard y flujo de trabajo (Live)

- Estado PLC en vivo por WS; detalle y prueba en “Configuración > PLC”.
- Últimos valores: añade tags al gráfico con el botón “Añadir”.
- Gráfico en tiempo real: eje temporal real (adapter date-fns) y zoom/pan (chartjs-plugin-zoom).
- Ventana configurable (1 s–15 min) con precarga de histórico vía `/api/history` y streaming WS.
- Exporta datos del gráfico a CSV desde el Dashboard o vía `/api/history.csv`.
- Panel “PLC Test” para probar direcciones S7 (DB/M/I/Q) y gestionar variables de prueba.

## Configuración (.env)

Claves (ver `.env.example`):
- `app_name`, `debug`, `secret_key`, `session_ttl_seconds`
- `bootstrap_admin_user`, `bootstrap_admin_password`
- `plc_host`, `plc_rack`, `plc_slot`, `plc_port`, `plc_timeout_ms`
- `history_retention_days`

Cambios desde la UI de Configuración persisten en `.env` preservando comentarios.

## Simulador PLC (S7)

Incluye servidor snap7 embebido y GUI ligera.

- GUI: `app_v1/src_examples/plc_simulator_gui.py`
  - Áreas: DB0/DB1 (por defecto 256 B), PA/TM/CT y MK (Merker) si la lib lo soporta.
  - Merkers MW0/MW2/MW4/MW6 editables; opcional “Espejar MWx → DB0.DBWx”.
  - Recomendado usar puerto alto (1102).

- CLI: `app_v1/src_examples/plc_simulator_cli.py`
  - Registrar DBs: `--db DB1:256 --db DB2:128`.
  - Comandos `set/get/dump/fill`.

Ejemplos:

```bash
# Puerto alto (sin privilegios)
./bin/python app_v1/src_examples/plc_simulator_gui.py --port 1102
# o
./bin/python app_v1/src_examples/plc_simulator_cli.py --port 1102 --db DB1:256

# Ajuste del cliente (en .env o Settings > PLC)
plc_host=127.0.0.1
plc_port=1102
plc_rack=0
plc_slot=1
```

Puerto 102: requiere privilegios en Linux. Opciones:

```bash
# Ejecutar como root (no recomendado)
sudo ./bin/python app_v1/src_examples/plc_simulator_gui.py --port 102
# O dar capacidad al intérprete del venv
sudo setcap 'cap_net_bind_service=+ep' "$(readlink -f ./bin/python3)"
```

Compatibilidad python-snap7: detección de `SrvArea`/`srvArea*` y uso de `ctypes.c_uint8` para buffers (evita `WordLen.Byte.ctype`).

Tags recomendados en la app:
- Leer MK directo: `mw{off}` (si MK está registrado)
- O usar espejo: `db0.dbw{off}` con la casilla de espejo habilitada en la GUI

## Directorios

- `app_v1/` — API (FastAPI), Core (DB/modelos/seguridad/tags), Drivers (S7), Visión
- `templates/` — Jinja2 (dashboard, settings, trends, alarms, pattern)
- `static/` — CSS/estáticos
- `docs/` — arquitectura, manuales, diagramas

## Base de datos

- `SQLite` embebido (`scada.db`) con `SQLAlchemy`
- Índice `idx_sample_tag_ts` para consultas eficientes

## Roadmap

- Motor de tags con scheduler/deadband (ampliar)
- Más tipos de comparación en visión y persistencia de patrón en DB
- Métricas/monitoring y logs estructurados
- Export/backup integrado de DB

## Notas (Visión)

- Para similitud alta en IoU, usa los mismos parámetros/ROI con los que capturaste el patrón.
- “Umbral” suele ser más estable que “Canny” para IoU.
- Frames se envían en JPEG (0.6) para menor latencia; se puede habilitar PNG si necesitas mayor fidelidad.
