# plc_simulator.py
import time
import logging
from snap7 import server as _S
from snap7.server import Server
# Detección robusta: preferir lo que expone la build
if all(hasattr(_S, name) for name in ('srvAreaDB','srvAreaPA','srvAreaTM','srvAreaCT','srvAreaMK')):
    srvAreaDB, srvAreaPA, srvAreaTM, srvAreaCT, srvAreaMK = _S.srvAreaDB, _S.srvAreaPA, _S.srvAreaTM, _S.srvAreaCT, _S.srvAreaMK  # type: ignore
elif hasattr(_S, 'SrvArea'):
    _SrvArea = getattr(_S, 'SrvArea')  # type: ignore
    srvAreaDB, srvAreaPA, srvAreaTM, srvAreaCT, srvAreaMK = _SrvArea.DB, _SrvArea.PA, _SrvArea.TM, _SrvArea.CT, _SrvArea.MK  # type: ignore
else:
    _SrvArea = None
    try:
        import snap7.type as _T  # type: ignore
        if hasattr(_T, 'SrvArea'):
            _SrvArea = _T.SrvArea  # type: ignore
    except Exception:
        _SrvArea = None
    if _SrvArea is None:
        try:
            import snap7.types as _TT  # type: ignore
            if hasattr(_TT, 'SrvArea'):
                _SrvArea = _TT.SrvArea  # type: ignore
            elif all(hasattr(_TT, n) for n in ('srvAreaDB','srvAreaPA','srvAreaTM','srvAreaCT','srvAreaMK')):
                srvAreaDB, srvAreaPA, srvAreaTM, srvAreaCT, srvAreaMK = _TT.srvAreaDB, _TT.srvAreaPA, _TT.srvAreaTM, _TT.srvAreaCT, _TT.srvAreaMK  # type: ignore
            elif hasattr(_TT, 'Areas'):
                _SrvArea = _TT.Areas  # type: ignore
        except Exception:
            pass
    if _SrvArea is not None:
        srvAreaDB, srvAreaPA, srvAreaTM, srvAreaCT, srvAreaMK = _SrvArea.DB, _SrvArea.PA, _SrvArea.TM, _SrvArea.CT, _SrvArea.MK  # type: ignore
    elif not all(name in globals() for name in ('srvAreaDB','srvAreaPA','srvAreaTM','srvAreaCT','srvAreaMK')):
        raise SystemExit('python-snap7 no provee SrvArea/srvArea* compatibles')
from ctypes import c_uint8

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def run_plc_simulator():
    """
    This function runs a simulated Siemens S7 PLC server.
    """
    srv = Server(log=False)  # Set to True to see snap7 server logs

    # Define memory areas for the PLC
    # DB 1: Data Block 1, 256 bytes
    # PA: Process Inputs, 256 bytes
    # TM: Timers, 256 bytes
    # CT: Counters, 256 bytes
    size = 256
    db1 = (c_uint8 * size)()
    pa  = (c_uint8 * size)()
    tm  = (c_uint8 * size)()
    ct  = (c_uint8 * size)()
    mk  = (c_uint8 * size)()

    # Register the memory areas with the server
    srv.register_area(srvAreaDB, 1, db1)
    srv.register_area(srvAreaPA, 1, pa)
    srv.register_area(srvAreaTM, 1, tm)
    srv.register_area(srvAreaCT, 1, ct)
    try:
        srv.register_area(srvAreaMK, 1, mk)
    except Exception:
        pass

    # Start the server on port 102 (default for S7)
    # Note: Running on port 102 may require root privileges.
    # If you encounter permission errors, you can use a higher port, e.g., 1102.
    try:
        srv.start(102)
        logger.info("==================================================")
        logger.info("  Siemens S7 PLC Simulator running on 0.0.0.0:102  ")
        logger.info("  DB1 registered with 256 bytes.                 ")
        logger.info("  Press Ctrl+C to stop the simulator.            ")
        logger.info("==================================================")

        # Main loop to keep the server running
        while True:
            # You can optionally handle server events here
            event = srv.pick_event()
            if event:
                logger.info(f"Event: {srv.event_text(event)}")
            time.sleep(0.5)

    except KeyboardInterrupt:
        logger.info("Stopping PLC simulator...")
        srv.stop()
        srv.destroy()
        logger.info("PLC simulator stopped.")
    except Exception as e:
        logger.error(f"An error occurred: {e}")
        logger.error("Failed to start PLC simulator. If you are on a Unix-like system, you may need to run this script with 'sudo' to use port 102.")
        srv.destroy()


if __name__ == "__main__":
    run_plc_simulator()
