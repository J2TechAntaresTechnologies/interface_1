# Arquitectura — SCADA Web Ligero en Python

Última actualización: 2025-09-09

Objetivos:
- SCADA/HMI accesible por web con latencias “soft real-time” (100–500 ms)
- Conectividad PLC multi-marca (inicio: Siemens S7 vía `python-snap7`)
- Visión (cam USB; más adelante IP/RTSP)
- Historian, alarmas, eventos y auditoría
- Dependencias gratuitas y ligeras; persistencia en `SQLite`

## Tecnologías

- Backend: `FastAPI` (ASGI) + `uvicorn`
- Modelado/Config: `pydantic`, `pydantic-settings`
- Persistencia: `SQLite` + `SQLAlchemy`
- PLC Siemens: `python-snap7` (cliente y simulación básica)
- Visión: `opencv-python-headless`, `numpy`
- Tiempo real: WebSocket nativo de FastAPI (Starlette)
- Event bus: `asyncio` in-process (opcional Redis en futuro)

## Estado actual (resumen)

- Implementado: autenticación/roles, navegación, Dashboard/Settings/Trends/Alarms/About, CRUD tags/alarms, export/import JSON, prueba PLC, persistencia `.env`, DB SQLite con índice y retención, WebSocket, historian básico, y app de Visión (Patrón) con extracción/comparación en vivo, overlay y diff (IoU/precision/recall), logging CSV, y persistencia básica del patrón (guardar/listar/cargar último).
- En progreso: ampliar scheduler de tags y deadband, métricas/monitoring, gestión de múltiples patrones/perfiles y carga avanzada.

## Principios de diseño

- Modularidad por dominios: `core/` (tags, alarmas, historian), `drivers/` (PLC), `vision/`, `api/`
- Separación de procesos sólo cuando sea necesario (visión intensiva)
- Reintentos y reconexión en drivers; “quality” de datos (Good/Bad/Uncertain)
- Downsampling y deadband para trends; auditoría y trazabilidad

## Componentes

```mermaid
flowchart LR
  subgraph UI[UI Web]
    HMI[HMI/React u otra] -- WS --> WSAPI[WebSocket API]
    HMI --- REST --> RESTAPI[REST API]
  end

  subgraph API[FastAPI]
    RESTAPI
    WSAPI
    SVC[Servicios/Core]
  end

  subgraph CORE[Core]
    TAGS[Tags & Escaneo]
    ALARM[Motor de Alarmas]
    HIST[Historian]
    BUS[(EventBus asyncio)]
  end

  subgraph IO[Dispositivos]
    PLC[Siemens S7 (python-snap7)]
    CAM[Cam USB (OpenCV)]
  end

  RESTAPI <--> SVC
  WSAPI <--> BUS
  SVC <--> TAGS
  TAGS <--> PLC
  TAGS --> BUS
  ALARM <--> BUS
  CAM --> BUS
  SVC <--> HIST
  HIST --- SQLite[(SQLite DB)]
```

## Modelo de datos (resumen)

- Tags: definición y escaneo
  - `tag(id, name, path, datatype, eu, scale, scan_ms, deadband, enable)`
- Historian: series temporales
  - `sample(id, tag_id, ts_ns, value_num, value_txt, quality)`; índice `(tag_id, ts_ns)`
- Alarmas: estado y auditoría
  - `alarm_def(id, tag_id, type, threshold, priority, deadband)`
  - `alarm_evt(id, def_id, ts_active, ts_ack, ts_return, state, by)`
- Eventos/Auditoría: acciones importantes (ack, login, cambios config)

Notas:
- `SQLite` soporta índices y transacciones; para alto volumen se usará downsampling y particionado lógico por día (tablas con sufijo).
- `SQLAlchemy` permite cambiar a otra base en el futuro sin reescribir dominios.

## Escaneo y publicación de datos

```mermaid
sequenceDiagram
  participant PLC as PLC S7
  participant DRV as Driver snap7
  participant TAG as Motor Tags
  participant BUS as EventBus
  participant WS as WebSocket
  loop cada scan_ms
    TAG->>DRV: read(area, db, start, size)
    DRV-->>TAG: value, quality, ts
    TAG->>BUS: publish(tag_update)
    TAG->>DB: append(sample)
    BUS-->>WS: push delta (deadband)
  end
```

## Alarmas (ciclo de vida)

```mermaid
stateDiagram-v2
  [*] --> Normal
  Normal --> Active: condición verdadera
  Active --> Acknowledged: operador ACK
  Acknowledged --> Normal: condición vuelve a normal
  Active --> Shelved: operador aplaza
  Shelved --> Active: expira aplazamiento o condición cambia
```

## Visión (Patrón)

```mermaid
flowchart LR
  UI[UI /pattern] -->|frame JPEG + params| API_extract[preview_mask/extract/compare]
  API_extract --> CV[OpenCV: gray -> blur -> ROI -> (canny|thresh) -> morph]
  CV --> CNT[contours/hu | mask]
  CNT --> RESP[similaridad/bbox/preview]
  RESP --> UI
  CNT -. opcional .-> LOG[(CSV)]
```

## Seguridad y operación

- Usuarios/roles a nivel API (fase 2). HTTPS detrás de Nginx/Caddy si se expone.
- Liveness/Readiness vía endpoints; logging estructurado; métricas (fase 2).
- Backups: copiar archivos `.db` (SQLite) con checkpoint seguro.
