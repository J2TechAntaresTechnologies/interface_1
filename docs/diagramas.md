# Diagramas de flujo — SCADA Ligero

Última actualización: 2025-09-09

Nota: estos diagramas representan la intención del diseño. Varias partes ya están implementadas (historian básico, WS, alarmas runtime, visión patrón) y se continuarán ampliando.

## Flujo: Escaneo de Tags (S7-1200)

```mermaid
flowchart TD
  A[Scheduler asyncio] --> B{Tick scan_ms}
  B -->|sí| C[Leer bloque DB con snap7]
  C --> D[Parseo y mapping a tipos]
  D --> E{Deadband/Histeresis}
  E -->|cambia| F[Publicar en EventBus]
  F --> G[Persistir en SQLite]
  F --> H[Emitir por WebSocket]
  E -->|no cambia| I[Ignorar]
  B -->|no| A
```

## Flujo: WebSocket hacia UI

```mermaid
sequenceDiagram
  participant UI
  participant WS as WS Backend
  participant BUS as EventBus
  UI->>WS: conectar (suscripción a tags)
  BUS-->>WS: tag_update(tag, value, ts)
  WS-->>UI: delta JSON (compresión opcional)
```

## Flujo: Alarmas

```mermaid
flowchart LR
  U[Update de Tag] --> C{Condición alarma}
  C -->|true| A[Activar]
  A --> L[Log evento]
  A --> N[Notificar a UI]
  N --> K{ACK de operador}
  K -->|ACK| R[Transición a Acknowledged]
  C -->|false| Z[Sin cambios]
```

## Flujo: Visión (Patrón)

```mermaid
sequenceDiagram
  participant UI as UI /pattern
  participant API as FastAPI (pattern)
  participant CV as OpenCV
  UI->>API: preview_mask(image_b64, params)
  API->>CV: preprocess(gray, blur, ROI, canny/thresh, morph)
  CV-->>API: mask
  API-->>UI: mask PNG
  UI->>API: extract(image_b64, params)
  API->>CV: findContours + Hu
  CV-->>API: pattern(contour, hu, mask)
  API-->>UI: preview + bbox
  UI->>API: compare(image_b64, params)
  API->>CV: matchShapes | IoU(mask)
  CV-->>API: similarity, bbox
  API-->>UI: similarity %, bbox
```
