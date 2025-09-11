---
title: "Árbol de Conceptos — SCADA Web Python"
version: 1.0
date: 2025-09-11
formats: [video, podcast, blog]
audiencia: [ingeniería, operaciones, IT/OT, innovación]
tags: [SCADA, S7, snap7, FastAPI, WebSocket, Historian, Alarmas, Visión, CPS, Industria 4.0]
---

# Objetivo

Proveer un árbol de conceptos y guiones base para producir:
- Video (8–10 min) mostrando la app, diseño y demo en vivo.
- Podcast (30–40 min) profundizando en arquitectura, casos de uso e integración CPS.
- Artículo/Notebook de referencia con enlaces a docs y comandos clave.

# Resumen (Elevator Pitch)

Una plataforma SCADA/HMI web, 100% Python (FastAPI + WebSocket), con:
- Conectividad PLC Siemens S7 (python-snap7) y simulador embebido.
- Dashboard en tiempo real, historian ligero (SQLite) y motor de alarmas.
- Módulo de visión por computador (OpenCV) integrado.
- Diseñada para PoCs ágiles, laboratorios y pilotos industriales en edge/IT.

# Arquitectura (alto nivel)

- Backend: FastAPI, SQLAlchemy, Jinja2, WebSocket.
- Conectividad PLC: `python-snap7` (cliente y server simulador).
- Datos: SQLite para muestras y configuración.
- UI: Dashboard, Settings, Trends, Alarms, Vision (patrón/comparación).
- Streaming: Deltas de tags por `/ws` (WebSocket).

# Componentes principales

- API Server (`app_v1/api/server.py`): rutas HTML/REST/WS, seguridad, settings, endpoints historian/tags/alarms/visión.
- Motor de Tags (`app_v1/core/tags.py`): lectura S7, deadband, escalas, publicación WS, persistencia.
- Historian (tabla `sample`): almacenamiento y APIs `/api/history` y `history.csv`.
- Alarmas: definición, activación runtime (high/low/bool_true), ACK/cierre y conteos live.
- Visión (`app_v1/vision/pattern.py`): extracción/comparación de patrón (Hu/IoU), overlays y logs CSV.
- Simulador S7 (GUI/CLI): `plc_simulator_gui.py` y `plc_simulator_cli.py` con MK/DB/PA/TM/CT.
- UI (plantillas en `templates/`): Dashboard (tiempo real + zoom), Trends (Live ON), Settings, Alarms, Pattern.

# Características clave (bullet)

- Tiempo real: Dashboard con eje temporal real y zoom/pan; WS para deltas.
- Tendencias: Live ON por defecto, histórico + streaming.
- Recarga dinámica de tags: cambios desde Settings sin reiniciar el backend.
- Simulador S7: MK (Merkers) registrado y espejo MWx→DB0 opcional.
- Compatibilidad snap7: autodetección `SrvArea`/`srvArea*`, buffers `ctypes.c_uint8` (sin `WordLen.ctype`).
- Seguridad ligera: sesión con cookies HTTPOnly, roles (admin/operator/viewer).
- Portabilidad: Python puro, SQLite, sin dependencias pesadas.

# Flujo de datos (conceptual)

PLC/S7 → Motor de Tags → Historian (SQLite) → Broadcast WS → UI (Dashboard/Trends)

Visión (OpenCV) → API patrón/IoU → UI Pattern → (opcional) Alarma/Log CSV

# Integración en Industria (CPS)

- IT/OT bridging: acceso controlado a datos de PLC para dashboards/analytics.
- Edge computing: despliegue en gateways industriales (x86/ARM) con cámara y red local.
- Gemelos digitales: tags + visión como señales observables para digital twin.
- Mantenimiento predictivo: tendencias + umbrales/estadísticos.
- Calidad visual: patrón/IoU para presencia/posición/forma.
- Trazabilidad: logs de eventos, CSVs y posibilidad de exportar a TSDB.
- Energía/eficiencia: monitoreo de variables eléctricas/proceso.

# Casos de uso (ejemplos)

- Línea de packaging: lectura de contadores, calidad por visión (posición/sello), OEE simple.
- Planta de tratamiento: niveles/caudales, alarmas high/low y reportes.
- Célula robótica: estados y tiempos de ciclo, visión para verificación.
- Microgrid: monitor de energía con alarmas y tendencias.
- Banco de pruebas: simulador + dashboard para formación y pruebas de integración.

# Integraciones de alta tecnología

- AI/ML: detección de anomalías en series temporales (futuro) y clasificación de defectos.
- LLM Copilot: asistencia en configuración de tags, queries y generación de reportes.
- Cloud/Edge: sincronización selectiva a nubes o TSDB (Influx/Timescale) vía exportadores.
- Mensajería: MQTT/Kafka para integración con MES/ERP.
- Contenedores: Docker/Podman para despliegue reproducible; K8s opcional.

# Ciberseguridad (mínimos)

- Zonas: separar redes PLC/OT y UI/IT; usar NAT/firewalls.
- Cifrado: TLS/Reverse proxy (Nginx/Caddy) para UI/WS.
- Acceso: roles y sesiones; hardening de credenciales.
- Superficie: puertos mínimos abiertos; 1102 preferido en simulación.
- Auditoría: almacenar cambios clave (tags/settings) y eventos.

# Roadmap resumido

- Protocolos: OPC UA, Modbus/TCP, Profinet (gateway).
- Historian: downsampling avanzado (min/max/avg), agregaciones por ventana.
- Alarmas: shelving, prioridades y auditoría avanzada.
- Plugins: conectores a TSDB, brokers y ML.
- Observabilidad: métricas y logs estructurados.

# Guion para Video (8–10 min)

- 0:00 Hook: “SCADA web 100% Python con visión integrada”.
- 0:20 Resumen del stack y objetivos.
- 0:45 Demo simulador S7 (GUI) en puerto 1102.
- 1:30 Ajuste de PLC en Settings y creación de 1–2 tags (mw0 / db0.dbw0).
- 2:20 Dashboard: añadir tags, ver live + zoom/pan; cambiar rango.
- 3:20 Tendencias: Live ON por defecto, histórico + streaming.
- 4:10 Alarmas: definir y ver transición (high/low/bool_true).
- 5:00 Visión: extraer patrón y demo rápida de comparación IoU.
- 6:20 Arquitectura en 1 slide (backend/WS/historian/snap7/visión).
- 7:20 Casos de uso (2–3 bullets) y extensiones futuras.
- 8:30 CTA: repo, docs, cómo probar y contribuir.

# Guion para Podcast (30–40 min)

- Intro (2–3 min): motivación y contexto OT/IT.
- Historia del proyecto (5 min): decisiones tecnológicas y trade-offs.
- Arquitectura (8 min): componentes, WS, historización, seguridad.
- Integración CPS (8 min): casos reales, visión, simulador.
- Retos (5 min): latencias, compatibilidad, ciberseguridad.
- Roadmap (5 min): protocolos, TSDB, plugins ML.
- Cierre (2 min): comunidad y próximos pasos.

# Storyboard (Video)

- Escena 1: Presentación + pitch con overlay de arquitectura.
- Escena 2: Lanzar simulador y ajustar Settings.
- Escena 3: Dashboard en vivo (añadir tag, zoom/pan, rango).
- Escena 4: Trends Live + comparación con histórico.
- Escena 5: Alarmas en acción.
- Escena 6: Visión (captura patrón y comparación).
- Escena 7: Casos de uso y CTA.

# Prompt Bank (para LLMs)

- Títulos YouTube: “SCADA web con Python y visión — demo en vivo”.
- Descripción: “Conectividad S7, WebSocket, historian y visión integrada. Open-source PoC para Industria 4.0”.
- Miniaturas: “Live Dashboard · S7 · Vision AI”.
- Q&A: “¿Cómo integrar OPC UA?”, “¿Cómo escalar a TSDB?”, “¿Seguridad para 102 vs 1102?”.
- Blog: “De PoC a piloto: pasos y riesgos”.

# Glosario

- SCADA/HMI, Historian, Deadband, WS (WebSocket), CPS, OT/IT, IoU (Intersection over Union), MK/DB/PA/TM/CT (áreas S7).

# Checklist de producción

- [ ] Simulador S7 arrancado (1102) y Settings alineado.
- [ ] Tags creados y visibles en dashboard/trends.
- [ ] Alarmas definidas para demo (umbral y deadband).
- [ ] Patrón de visión preparado y reproducible.
- [ ] Capturas/overlay y assets de marca listos.
- [ ] Guiones y tiempos ensayados.

# Anexos (comandos y enlaces)

```bash
# Backend (desarrollo)
uvicorn app_v1.api.server:app --reload --port 8000

# Simulador S7 (GUI)
./bin/python app_v1/src_examples/plc_simulator_gui.py --port 1102

# Cliente PLC en .env (o Settings)
plc_host=127.0.0.1
plc_port=1102
plc_rack=0
plc_slot=1
```

- Endpoints clave: `/api/tags/latest`, `/api/history`, `/api/plc/test`, `/api/plc/read`, `/api/plc/write`, `/ws`.
- Documentos: `docs/plc_simulator.md`, `docs/dashboard_live.md`, `README.md`.

