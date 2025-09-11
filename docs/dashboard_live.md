# Dashboard en tiempo real

El Dashboard muestra últimos valores y un gráfico en vivo por WebSocket. Soporta precarga de histórico y zoom/pan.

## Funcionamiento

- El backend transmite eventos `tag` por `/ws` cuando llega una lectura nueva del motor de tags.
- El Dashboard mantiene una ventana temporal (1 s–15 min) y precarga histórico con `/api/history` al cambiarla.
- El gráfico usa eje temporal real (adapter date-fns) y `chartjs-plugin-zoom` para zoom/pan.

## Uso

1) Asegura que el PLC (o simulador) esté conectado (badge “PLC conectado”).
2) En “Últimos valores”, pulsa “Añadir” en un tag para graficarlo.
3) Cambia el “Rango” para ajustar la ventana; el histórico se precarga automáticamente.
4) Usa la rueda del mouse para zoom horizontal o arrastra para pan.
5) Exporta CSV desde el botón “Exportar CSV” (dashboard) o vía `GET /api/history.csv`.

## Tendencias (página dedicada)

- Live ON está activo por defecto y escucha `/ws`.
- Puedes cargar histórico para uno o varios tags y seguir en vivo.

## Recarga dinámica de tags

- Al crear/editar/borrar/importar tags en Settings, el motor se recarga en caliente (sin reiniciar Uvicorn).

