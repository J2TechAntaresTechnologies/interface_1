# Estado del Proyecto — SCADA Web en Python

Fecha: 2025-09-11

Este documento resume el estado actual del proyecto, su arquitectura, capacidades implementadas, brecha frente a objetivos, y próximos pasos sugeridos.

## Resumen ejecutivo

- MVP funcional de SCADA/HMI web en Python 3.10 con FastAPI + WebSocket, SQLite y módulos para PLC Siemens S7 (python-snap7) y visión por computador (OpenCV).
- UI con vistas de Dashboard, Configuración, Tendencias, Alarmas, Acerca y Visión (Patrón). Autenticación con roles (admin/operator/viewer).
- Historian básico y motor de alarmas operacional. Motor de tags (lectura S7) con deadband y escalas de ingeniería.
- Visión: extracción de patrón, comparación en vivo (Hu/IoU), overlay y diff (IoU/precision/recall), logging CSV, persistencia de patrones (guardar/listar/cargar último).

## Inventario del repositorio

- `app_v1/`
  - `api/server.py`: FastAPI (rutas HTML + REST + WS), seguridad, settings UI, endpoints historian/tags/alarms/patrón.
  - `core/`: `settings.py`, `db.py`, `models.py`, `bootstrap.py`, `security.py`, `tags.py`, `navigation.py`.
  - `drivers/`: `snap7_client.py` (cliente Siemens S7 mínimo).
  - `vision/`: `pattern.py` (pipeline de patrón/IOU/overlay/diff).
  - `src_examples/`: simuladores S7 (server CLI/menú) y ejemplos.
- `templates/`: Jinja2 (dashboard, settings, trends, alarms, pattern, base, login, etc.).
- `static/style.css`: estilos base.
- `docs/`: arquitectura, diagramas, manual de programación y aprendizaje (actualizados).
- Otros: `requirements.txt`, `.env.example`, `.gitignore`, `scada.db` (SQLite), `scada_vision_log.csv`.

## Capacidades implementadas

- Autenticación/roles: login con cookies HTTPOnly; admin inicial desde `.env` (bootstrap).
- Navegación por rol: filtrado de ítems (core/navigation).
- Configuración: general, sesión y PLC con persistencia en `.env` preservando comentarios.
- Tags: CRUD, lectura S7 con parser de direcciones (DB/M/I/Q), deadband, escalas (eu/mult/offset/eng_min/eng_max), publicación por WS y persistencia en `sample`.
- Historian: almacenamiento de muestras y API JSON/CSV con índice `(tag_id, ts_ns)` + retención por días.
- Alarmas: definiciones por tag, detección runtime (high/low/bool_true), ACK y cierre por histeresis; conteo en vivo por WS.
- Visión (Patrón): extracción de contorno/hu o máscara, comparación Hu/IoU, preview de máscara, overlay patrón+frame, diff con IoU/precision/recall, logging CSV, persistencia de patrón (guardar/listar/cargar último).

## Endpoints destacados

- Health/Auth: `/health`, `/login` GET/POST, `/logout`.
- UI: `/`, `/settings`, `/trends`, `/alarms`, `/about`, `/pattern`.
- WS: `/ws` (estado PLC, alarmas, curvas simuladas, deltas de tags).
- Historian: `/api/history`, `/api/history.csv`.
- PLC: `/api/plc/test` (acepta `host/rack/slot/port/path/size`).
- Menú: `/api/nav`.
- Visión (Patrón):
  - `GET /api/pattern/status`
  - `POST /api/pattern/extract` (form-data file) y `POST /api/pattern/extract_frame` (image_b64)
  - `POST /api/pattern/compare`, `POST /api/pattern/preview_mask`
  - `POST /api/pattern/overlay`, `POST /api/pattern/diff`
  - `GET /api/pattern/log.csv`, `POST /api/pattern/save`, `GET /api/pattern/list`, `POST /api/pattern/load_latest`

## Dependencias y requisitos

- Backend: FastAPI, Uvicorn, SQLAlchemy, Jinja2.
- Seguridad: itsdangerous, passlib[bcrypt].
- PLC: python-snap7 (opcional para simulación/pruebas reales).
- Visión: opencv-python-headless, numpy.
- Config: pydantic, pydantic-settings.

Instalación sugerida: ver README (venv, `pip install -r requirements.txt`).

## Datos y persistencia

- SQLite `scada.db` con ORM SQLAlchemy. Índice `idx_sample_tag_ts` creado en bootstrap. Retención por días configurable.
- `.env` con claves: `app_name`, `debug`, `secret_key`, `session_ttl_seconds`, `bootstrap_admin_*`, `plc_*`, `history_retention_days`.
- Visión: patrones guardados como máscara PNG (BLOB) + parámetros y metadatos en `VisionPattern`.

## Simulación PLC

- Arranque rápido (puerto alto recomendado):

```bash
./bin/python app_v1/src_examples/plc_simulator_gui.py --port 1102
# o CLI
./bin/python app_v1/src_examples/plc_simulator_cli.py --port 1102 --db DB1:256

# Ajustar el cliente
# .env: plc_host=127.0.0.1 plc_port=1102 plc_rack=0 plc_slot=1
```

## Cambios recientes (2025-09-11)

- Dashboard: eje temporal real y zoom/pan; precarga histórico + WS.
- Tendencias: Live ON por defecto.
- Motor de tags: recarga dinámica sin reiniciar.
- Simulador: registro de MK y compatibilidad snap7 mejorada.

## Observaciones y gaps actuales

- Motor de tags: básico; agrupa por `scan_ms` y hace reconexión con backoff. Falta scheduler más rico (suscripción por cliente, prioridades, pooling por área) y métricas.
- Historian: faltan APIs de downsampling server-side para grandes rangos y UI de tendencias consolidada (ahora preview en dashboard + APIs de curvas).
- Alarmas: modelo funcional pero sin “shelving” temporizado ni auditoría detallada (quién/desde dónde) y sin notificaciones externas.
- Seguridad: no hay 2FA/CSRF; HTTPS depende del front (Nginx/Caddy). Roles básicos.
- Visión: persistencia básica implementada (guardar/listar/cargar último); falta gestión avanzada de patrones (nombres únicos, selección y carga en UI, borrado) y perfiles de parámetros.
- Logging: no hay estructura/rotación centralizada ni métricas de rendimiento (FPS/CPU/latencias). CSV local para visión.

## Próximos pasos sugeridos (priorizados)

1) Tags/historian
 - Scheduler `asyncio` con pooling por bloque y colas por prioridad.
 - Downsampling en consultas (e.g., min/max/avg por intervalos) y API paginada.
 - Métricas básicas (lecturas/s, latencias, errores, reconexiones) y health.

2) Alarmas
 - Estados extendidos (shelved), temporizadores y auditoría (usuario, IP, motivo).
 - Filtros por prioridad y exportación de eventos.

3) Visión
 - UI para gestionar patrones guardados (selección/carga/borrado/renombrado).
 - Perfiles de parámetros y presets (según escena).
 - Métricas de rendimiento y opción de PNG frente a JPEG para menor pérdida.

4) Operación
 - Logging estructurado (JSON) y rotación.
 - Dockerfile y compose para despliegue reproducible.
 - Backups automatizados de `scada.db` y configuración.

## Riesgos/notas

- `python-snap7` en Linux puede requerir permisos para puerto 102; se sugiere usar un puerto alto (p. ej., 1102) en simulación.
- OpenCV headless evita dependencias de GUI, pero cámaras en contenedores requieren permisos/dispositivos adecuados.
- SQLite es suficiente para MVP; para mayor concurrencia/volumen, considerar PostgreSQL a futuro.

---

Contacto: ver cabecera del repo y comentarios en archivos clave.
