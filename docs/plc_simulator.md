# Simulador PLC (Siemens S7)

Este repositorio incluye un simulador snap7-server con GUI y CLI para pruebas locales sin PLC físico.

## Componentes

- GUI: `app_v1/src_examples/plc_simulator_gui.py`
  - Áreas registradas: DB0/DB1 (por defecto 256 bytes), PA, TM, CT y MK (Merker) si la biblioteca lo soporta.
  - Edición rápida de Merkers: MW0/MW2/MW4/MW6.
  - Espejo opcional: MWx → `DB0.DBWx` (para clientes que no leen MK via server).
  - Compatibilidad amplia: evita `WordLen.Byte.ctype` usando `ctypes.c_uint8`; autodetección de constantes `SrvArea`/`srvArea*`.

- CLI: `app_v1/src_examples/plc_simulator_cli.py`
  - Registrar bases de datos con tamaño: `--db DB1:256 --db DB2:128`.
  - Comandos interactivos: `set`, `get`, `dump`, `fill`, `list`.

## Uso

```bash
# Recomendado: puerto alto (sin privilegios)
./bin/python app_v1/src_examples/plc_simulator_gui.py --port 1102
# CLI equivalente
./bin/python app_v1/src_examples/plc_simulator_cli.py --port 1102 --db DB1:256
```

Ajusta el cliente en la app web (Settings > PLC) o en `.env`:

```
plc_host=127.0.0.1
plc_port=1102
plc_rack=0
plc_slot=1
```

### Puerto 102 (opcional)

En Linux, el puerto 102 requiere privilegios. Opciones:

```bash
sudo ./bin/python app_v1/src_examples/plc_simulator_gui.py --port 102
# o habilitar cap_net_bind_service en el intérprete del venv
sudo setcap 'cap_net_bind_service=+ep' "$(readlink -f ./bin/python3)"
```

## Tags recomendados

- Usar `mw{off}` para Merkers (si MK está registrado por el server).
- O usar el espejo: `db0.dbw{off}` con “Espejar MWx → DB0.DBWx” activo en la GUI.

## Notas de compatibilidad snap7

- Algunas builds exponen enums como `snap7.server.SrvArea`, otras constantes enteras `srvAreaDB`/`srvAreaPA`/… (en `snap7.server` o `snap7.types`).
- El código autodetecta y usa la variante disponible.
- `WordLen.Byte.ctype` no se usa; los buffers son `ctypes.c_uint8 * size`.

