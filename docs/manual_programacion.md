# Manual de Programación — Guía Didáctica

Última actualización: 2025-09-09

Objetivo: documentar cómo está construido el proyecto y establecer patrones claros para contribuir de forma consistente. Este manual crecerá junto al desarrollo.

## Estilo y convenciones

- Python 3.10.12, tipado estático siempre que sea posible.
- PEP 8; nombres en `snake_case` para variables/funciones y `PascalCase` para clases.
- Docstrings concisos; comentarios sólo cuando aporten contexto no-obvio.
- Configuración por `.env` (minúsculas) usando `pydantic-settings`.
- Evitar acoplamiento: separar dominios (`core/`, `drivers/`, `vision/`, `api/`).

## Estructura del repo

```
app_v1/
  api/           # Endpoints, plantillas, dependencias de seguridad
  core/          # Settings, modelos ORM, bootstrap DB, seguridad, navegación
  drivers/       # Abstracciones de IO: PLCs, etc.
  vision/        # Integraciones de visión (placeholder)
docs/            # Arquitectura, diagramas, manuales
templates/       # Jinja2 (Dashboard, Login, Settings)
static/          # Estilos CSS
```

## Configuración

- Settings centrales en `app_v1/core/settings.py` definidos con `BaseSettings` y variables por `.env`.
- Claves soportadas (ver `.env.example`): `app_name`, `debug`, `secret_key`, `session_ttl_seconds`, `bootstrap_admin_*`, `plc_host`, `plc_rack`, `plc_slot`, `plc_port`, `plc_timeout_ms`, `history_retention_days`.
- Los cambios realizados desde la UI persisten en `.env` usando lógica que respeta comentarios existentes (ver `_update_env_file` en `app_v1/api/server.py`).

## Seguridad y autenticación

- Hashing de contraseñas con `passlib[bcrypt]` (ver `app_v1/core/security.py`).
- Sesiones firmadas con `itsdangerous` y expiración verificada al cargar (ver `app_v1/core/security.py`).
- Login y cookies HTTPOnly en `app_v1/api/server.py`.
- Dependencias: `require_login`, `require_operator_or_admin` y `require_admin` para proteger rutas.

## DB y modelos (ORM)

- Modelos principales en `app_v1/core/models.py` (`Tag`, `Sample`, `User`, `AlarmDef`, `AlarmEvt`, `TrendCurve`, `VisionPattern`).
- Creación de tablas en el arranque (`app_v1/core/bootstrap.py`).
- Usuario admin inicial garantizado (`app_v1/core/bootstrap.py`) con credenciales de `.env`.
- Patrón de uso de `SessionLocal` con contexto `with` en endpoints para transacciones atómicas.
- Índice `idx_sample_tag_ts` creado automáticamente en bootstrap para consultas de histórico eficientes.

## Endpoints y rutas

- Salud: `/health`.
- Autenticación: `/login` GET/POST, `/logout`.
- Dashboard: `/` (requiere login).
- Configuración (admin): `/settings` y POSTs asociados
  - General: `POST /settings/general`
  - Sesión: `POST /settings/session`
  - PLC: `POST /settings/plc`
  - Tags: `POST /settings/tags/add`, `POST /settings/tags/{id}/delete`
  - Alarmas: `POST /settings/alarms/add`, `POST /settings/alarms/{id}/delete`
  - Export/Import: `GET /settings/export`, `POST /settings/import`
- PLC:
  - Test: `GET /api/plc/test?host=&rack=&slot=&port=&path=&size=`
  - Lectura simple: `GET /api/plc/read?host=&rack=&slot=&port=&path=&datatype=`
  - Lote: `POST /api/plc/read_batch` (JSON `{items:[{name,path,datatype}]}`)
  - Escritura: `POST /api/plc/write` (JSON `{path,datatype,value}`) [operator/admin]
- Menú por rol: `GET /api/nav`.
- WebSocket: `/ws` (estado PLC, alarmas, tags/curvas)
 - Histórico JSON: `GET /api/history?tag_id=...&from_ns=...&to_ns=...&max_points=...`.
 - Histórico CSV: `GET /api/history.csv?tag_id=...`.
- PLC Test (variables de prueba):
  - `GET /api/plc_test/vars`, `POST /api/plc_test/vars`, `PATCH /api/plc_test/vars/{id}`, `DELETE /api/plc_test/vars/{id}`, `DELETE /api/plc_test/vars`
  - `GET /api/plc_test/vars/export`, `POST /api/plc_test/vars/import`
- Visión (Patrón):
  - Página `/pattern`
  - GET `/api/pattern/status`
  - POST `/api/pattern/extract` (multipart `file`) [operator/admin]
  - POST `/api/pattern/extract_frame` (JSON `image_b64`) [operator/admin]
  - POST `/api/pattern/clear` [operator/admin]
  - POST `/api/pattern/compare` (JSON `image_b64`)
  - POST `/api/pattern/preview_mask` (JSON `image_b64`)
  - GET `/api/pattern/log.csv`
  - POST `/api/pattern/overlay` (superposición patrón+frame)
  - POST `/api/pattern/diff` (IoU/precision/recall + overlay)
  - POST `/api/pattern/save` (guardar máscara/params)
  - GET `/api/pattern/list` (listar patrones guardados)
  - POST `/api/pattern/load_latest` (cargar último patrón)

## Plantillas y UI

- Directorio `templates/` con `login.html`, `dashboard.html`, `settings.html`, `trends.html`, `alarms.html`, `pattern.html`.
- Navegación generada por rol (`app_v1/core/navigation.py`).
- Mantener lógica de presentación en plantillas y lógica de negocio en `core/`.

## Drivers PLC (Siemens S7)

- Interfaz mínima definida en `app_v1/drivers/snap7_client.py:22` (`S7Client`) y `S7Config`.
- Lecturas típicas vía `db_read(db_number, start, size)`.
- Simulador de servidor S7 para pruebas locales en `app_v1/src_examples/plc_simulator.py:1` y guía rápida en `app_v1/src_examples/run_simu.txt:1`.
 - También hay variantes interactivas: `plc_simulator_cli.py` (consola) y `plc_simulator_menu.py` (menú). Arráncalas preferentemente en un puerto alto, por ejemplo `--port 1102`, y ajusta `plc_port=1102` en `.env`.

## Persistencia de configuración (.env) desde la UI

- Utilidad `_update_env_file` actualiza o crea `.env` preservando comentarios y el orden de líneas conocidas (`app_v1/api/server.py:22`).
  (ver `_update_env_file` en `app_v1/api/server.py`).
- Mantener nombres de claves en minúsculas para consistencia.

## Motor de Tags y WS (detalle)

- `TagEngine` agrupa lecturas por `scan_ms` y realiza reconexión con backoff.
- Aplica `deadband` y escalas de ingeniería antes de persistir y publicar.
- Publica deltas por WebSocket a todos los clientes conectados (`type: "tag"`).
- Retención de histórico controlada por `history_retention_days` con tarea de limpieza periódica.

## Visión (Patrón) — Detalles técnicos

- Módulo: `app_v1/vision/pattern.py`
  - `PatternParams`: parámetros de preprocesado (modo canny/umbral, blur, thresholds, invert, erode/dilate, α/β, ROI, `compare_mode`)
  - `extract_pattern(img, params) -> (Pattern|None, preview_bgr)`: extrae contorno dominante (con fallback de dilate para Canny) y calcula Hu; guarda `mask` para IoU
  - `compare_frame(img, params) -> dict`: compara con el patrón cargado por `matchShapes` (Hu) o por `mask_iou` (IoU) redimensionando si es necesario
  - `preview_mask(img, params) -> mask`: devuelve máscara binaria (para previsualización)
  - `overlay_blend(frame, pat, frame_mask) -> bgr`: superposición patrón+frame (verde/cian) y máscara actual (magenta)
  - `metrics_and_overlay(pmask, mask) -> {iou, precision, recall, overlay}`: métricas y overlay TP/FP/FN
  - `decode_data_url`/`encode_png_b64`: utilidades de codificación
- Estado del patrón se mantiene en memoria de proceso (`PatternState`) — suficiente para MVP
- Persistencia básica: `/api/pattern/save` guarda máscara/params en `VisionPattern`; `/api/pattern/list` lista; `/api/pattern/load_latest` reconstruye el patrón más reciente en memoria.
- En UI (`templates/pattern.html`):
  - Sliders en vivo (trackbars) con spans de valor, ROI con mouse y “Auto previsualizar” (debounce 200 ms)
  - Envío de frames como JPEG (0.6) desde canvas; endpoints JSON; overlay/diff disponibles desde la UI.
  - Roles: extraer/capturar/limpiar requieren operador/admin; comparar/preview requieren login

## Pruebas y desarrollo

- Recomendado: `pytest` (comentado en `requirements.txt`).
- Pruebas manuales:
  - Levantar API: `uvicorn app_v1.api.server:app --reload --port 8000`.
  - Login y recorrer `/settings`.
  - Probar `/api/plc/test` con o sin simulador activo.
  - `/pattern`: ajustar sliders y ROI, “Auto” previsualizar, capturar patrón y comparar; probar overlay/diff y guardar/cargar patrón.
- Backups: carpeta `BKP/` con snapshots `.tar.gz` cuando se solicite.

## Recetas comunes

- Crear un Tag por UI: completar nombre, path (por ejemplo `DB1.DBD0`), tipo (`int`, `real`, `bool`), `scan_ms` y `deadband`.
  - Opcionales: `Unidad (EU)`, `Escala mult` y `Escala offset` para convertir a ingeniería: `value = raw * mult + offset`; `Eng min/max` para acotar.
- Cambiar nombre de app y modo debug: `Configuración > General`.
- Rotar secret de sesión y TTL: `Configuración > Sesión`.
- Exportar configuración para versionar: `Configuración > Export` (guarda JSON).

## Roadmap técnico (resumen)

- Motor de tags con scheduler `asyncio` y deadband configurable (ampliar).
- Historian: lecturas paginadas, downsampling, y vistas de tendencias (UI).
- Motor de alarmas en runtime (ACK/shelve/auditoría) más completo.
- WS: suscripción a tags/alarms con filtros por cliente.
- Visión: gestión de múltiples patrones y perfiles de parámetros; métricas de desempeño.
