# Guion de Video Tutorial — SCADA Ligero

meta:
- title: SCADA Ligero — Tutorial Completo
- version: 1.0
- language: es-ES
- voice: narración clara y concisa, ritmo medio
- resolution: 1920x1080
- fps: 30
- brand_colors:
  - bg: "#0f172a"
  - panel: "#0b1220"
  - text: "#e5e7eb"
  - muted: "#9ca3af"
  - accent: "#22c55e"
- urls:
  - app: http://127.0.0.1:8000
  - login: http://127.0.0.1:8000/login
  - dashboard: http://127.0.0.1:8000/
  - plc_test: http://127.0.0.1:8000/plc_test
  - settings: http://127.0.0.1:8000/settings
  - trends: http://127.0.0.1:8000/trends
  - alarms: http://127.0.0.1:8000/alarms
  - about: http://127.0.0.1:8000/about
  - pattern: http://127.0.0.1:8000/pattern

instrucciones_generales:
- Mostrar cursor activo cliqueando los elementos.
- Insertar zoom suave sobre áreas editables (inputs/select/checkbox) y botones accionados.
- Usar callouts breves en pantalla: 3–5 palabras por callout.
- Mantener tomas por sección entre 10 y 45 segundos.
- Intercalar pantallas con terminal para pasos de instalación.

pre_requisitos:
- Python 3.10 o superior.
- pip instalado.
- (Opcional) Conexión o simulador PLC Siemens (python-snap7).

escenas:

1. Intro (10s)
- narración: "Bienvenido a SCADA Ligero: una plataforma web para monitoreo, tendencias, alarmas y visión por computador, 100% Python."
- overlay: "SCADA Ligero — FastAPI + SQLite + WebSocket + OpenCV"

2. Instalación (30s)
- pantalla: terminal
- acciones:
  - ejecutar: "python3.10 -m venv . && source bin/activate"
  - ejecutar: "pip install --upgrade pip && pip install -r requirements.txt"
  - ejecutar: "uvicorn app_v1.api.server:app --reload --port 8000"
- narración: "Crea un entorno virtual, instala dependencias, y arranca el servidor en modo desarrollo."
- overlay: "Servidor en http://127.0.0.1:8000"

3. Login y roles (25s)
- pantalla: navegador en /login
- acciones: completar `input[name=username]` con "admin" y `input[name=password]` con "admin", click en "Entrar".
- narración: "Inicia con el usuario administrador por defecto y cambia la contraseña luego en Configuración."
- overlay: "Roles: admin, operator, viewer"

4. Dashboard (60s)
- pantalla: /
- puntos:
  - PLC: estado en vivo y prueba rápida.
  - Tendencias rápidas: ventana de tiempo y selección de tags.
  - Alarmas activas: conteo.
  - Últimos valores: agregar al gráfico.
- acciones:
  - Mostrar `#range-select` y elegir "1 s", luego "30 s", luego "1 min".
  - Click en "Iniciar WS" y "Detener WS".
  - En "Últimos valores", click en botón "Añadir" de un tag y ver gráfica.
  - Click en "Exportar CSV" para descargar datos.
- narración: "Ajusta la ventana de tiempo, agrega tags al gráfico y exporta datos con un clic. El estado PLC se actualiza por WebSocket con polling adaptativo."

5. PLC Test (90s)
- pantalla: /plc_test
- puntos:
  - Configurar conexión: host, rack, slot, puerto.
  - Gestionar variables: nombre, path y tipo.
  - Lectura continua por lote y escritura por celda.
  - Importar/Exportar set de variables.
- acciones:
  - Completar `#host`, `#rack`, `#slot`, `#port`, click "Conectar".
  - En variables: setear "Nombre" y "Path" (p.ej., "DB1.DBD0"), elegir tipo y click "Agregar".
  - Click "Iniciar" para polling y observar valores.
  - Probar escritura en una fila con botón "Escribir".
  - Exportar con "Exportar", e importar pegando JSON con el prompt.
- narración: "Crea una lista de direcciones S7 y prueba lectura/escritura rápidamente. Guarda y comparte el set de pruebas."
- nota: "Si no hay PLC, usa el simulador en app_v1/src_examples y ajusta plc_port en .env."

6. Configuración — General y Sesión (35s)
- pantalla: /settings#general y /settings#session
- acciones:
  - Cambiar "Nombre de la app" y "Debug", click "Guardar".
  - En "Sesión", ajustar TTL y, opcional, rotar la clave secreta; click "Guardar".
- narración: "Los cambios aplican al vuelo y persisten en .env, sin reiniciar el servidor."

7. Configuración — PLC (35s)
- pantalla: /settings#plc
- acciones:
  - Completar host/rack/slot/puerto/timeout y click "Guardar".
  - Click "Probar conexión" y, opcional, prueba de lectura con un path.
- narración: "Define la conexión base del PLC. Puedes probar conectividad y lecturas puntuales desde aquí."

8. Tags (75s)
- pantalla: /settings#tags
- acciones:
  - Crear un tag: nombre, path (DB/M/I/Q), tipo, scan y deadband; opcionales: EU, escala y límites.
  - Click "Agregar". Mostrar tabla, click "Editar" para abrir edición.
  - Mostrar checkbox "habilitar" y su ayuda contextual.
  - Exportar Tags CSV.
- narración: "Administra tags con opciones de ingeniería y control de deadband. Puedes habilitar o deshabilitar su escaneo."

9. Alarmas (60s)
- pantalla: /settings#alarms
- acciones:
  - Crear alarma para un tag: tipo high/low/bool_true, umbral, prioridad, deadband y habilitar.
  - Mostrar tabla de alarmas y botón "Eliminar".
  - Ir a /alarms para ver listado y a Dashboard para el conteo en vivo.
- narración: "Define condiciones para activar alarmas. Acknowledge y retorno a normal se gestionan automáticamente."

10. Histórico y export (40s)
- pantalla: /
- acciones:
  - Desde Dashboard, con un tag seleccionado, click "Exportar CSV".
  - Mostrar endpoint /api/history con parámetros en la barra de direcciones.
- narración: "Consulta histórico en JSON o descarga CSV con downsampling automático para grandes rangos."

11. Tendencias (30s)
- pantalla: /trends
- narración: "Vista dedicada para tendencias. Las curvas configuradas se pueden gestionar vía API /api/trends."

12. Visión (Patrón) (90s)
- pantalla: /pattern
- acciones:
  - Cargar imagen o habilitar cámara.
  - Ajustar parámetros (canny/threshold, blur, ROI, invert, erode/dilate) y extraer patrón.
  - Comparar en vivo; alternar entre "Forma (Hu)" e "IoU".
  - Opcional: overlay y diff; habilitar log CSV; guardar patrón, listar y cargar el último.
- narración: "Extrae un contorno patrón y compara frames en vivo por forma o por solapamiento de máscaras."

13. Tema (Theme) (35s)
- pantalla: /settings#theme
- acciones:
  - Cambiar colores y fuente; guardar.
  - Click en "Restablecer tema por defecto".
- narración: "Personaliza la apariencia con variables CSS centralizadas."

14. Import/Export de Configuración (30s)
- pantalla: /settings#system
- acciones:
  - Click en "Exportar JSON" y vista previa del archivo.
  - Pegar JSON en el textarea y click "Importar".
- narración: "Exporta toda la configuración y reprodúcela en otras instancias de forma segura."

15. Seguridad y roles (25s)
- pantalla: /about
- narración: "Autenticación por cookies firmadas; roles admin, operator y viewer restringen acciones sensibles como escritura PLC o cambios de configuración."

16. Cierre (10s)
- narración: "SCADA Ligero: rápido para probar, simple de operar. Explora más en los documentos de la carpeta docs."

selectores_utiles:
- login:
  - username: "input[name='username']"
  - password: "input[name='password']"
  - submit: "form[action='/login'] button[type='submit']"
- dashboard:
  - range: "#range-select"
  - ws_start: "#btn-start"
  - ws_stop: "#btn-stop"
  - export_vars: "#btn-export-vars"
  - export_csv: "#btn-export-data"
  - plc_status: "#plc-status"
- plc_test:
  - host: "#host"
  - rack: "#rack"
  - slot: "#slot"
  - port: "#port"
  - timeout: "#timeout"
  - connect_btn: "#btn-connect"
  - var_name: "#var_name"
  - var_path: "#var_path"
  - var_type: "#var_type"
  - add_var: "#btn-add-var"
  - start: "#btn-start"
  - stop: "#btn-stop"
  - export: "#btn-export"
  - import: "#btn-import"
- settings_general:
  - app_name: "input[name='app_name']"
  - debug: "select[name='debug']"
  - save: "form[action='/settings/general'] button[type='submit']"
- settings_session:
  - ttl: "input[name='session_ttl_seconds']"
  - secret: "input[name='secret_key']"
  - save: "form[action='/settings/session'] button[type='submit']"
- settings_plc:
  - host: "input[name='plc_host']"
  - rack: "input[name='plc_rack']"
  - slot: "input[name='plc_slot']"
  - port: "input[name='plc_port']"
  - timeout: "input[name='plc_timeout_ms']"
  - save: "form[action='/settings/plc'] button[type='submit']"
- settings_tags:
  - name: "input[name='name']"
  - path: "input[name='path']"
  - datatype: "select[name='datatype']"
  - scan: "input[name='scan_ms']"
  - deadband: "input[name='deadband']"
  - enable: "input[name='enable']"
  - add: "form[action='/settings/tags/add'] button[type='submit']"
- settings_theme:
  - bg: "input[name='theme_bg']"
  - panel: "input[name='theme_panel']"
  - text: "input[name='theme_text']"
  - muted: "input[name='theme_muted']"
  - accent: "input[name='theme_accent']"
  - font: "select[name='theme_font']"
  - save: "form[action='/settings/theme'] button[type='submit']"
  - reset: "form[action='/settings/theme'] + form button[type='submit']"
- pattern:
  - status: "/api/pattern/status"
  - extract: "/api/pattern/extract"
  - compare: "/api/pattern/compare"
  - preview_mask: "/api/pattern/preview_mask"
  - overlay: "/api/pattern/overlay"
  - diff: "/api/pattern/diff"
  - save: "/api/pattern/save"
  - list: "/api/pattern/list"
  - load_latest: "/api/pattern/load_latest"

notas_operativas:
- Si usas el simulador S7, inicia alguno de los scripts en app_v1/src_examples y ajusta plc_port en .env o en Configuración.
- El usuario inicial y credenciales provienen de .env; cambia la contraseña tras el primer inicio.
- Los datos se guardan en scada.db (SQLite); exporta/respáldalo periódicamente.
- La retención de histórico se controla con history_retention_days.

