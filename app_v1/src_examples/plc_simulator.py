# plc_simulator.py
import time
import logging
from snap7.server import Server
try:
    # python-snap7 >=1.4 expone constantes específicas por módulo server
    from snap7.server import srvAreaDB, srvAreaPA, srvAreaTM, srvAreaCT, WordLen  # type: ignore
except Exception:  # pragma: no cover
    # Fallback genérico (algunas builds pueden diferir); si falla, el script avisará
    from snap7.types import WordLen  # type: ignore
    srvAreaDB = 0  # type: ignore
    srvAreaPA = 1  # type: ignore
    srvAreaTM = 2  # type: ignore
    srvAreaCT = 3  # type: ignore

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
    db1 = (WordLen.Byte.ctype * size)()
    pa  = (WordLen.Byte.ctype * size)()
    tm  = (WordLen.Byte.ctype * size)()
    ct  = (WordLen.Byte.ctype * size)()

    # Register the memory areas with the server
    srv.register_area(srvAreaDB, 1, db1)
    srv.register_area(srvAreaPA, 1, pa)
    srv.register_area(srvAreaTM, 1, tm)
    srv.register_area(srvAreaCT, 1, ct)

    # Start the server on port 102 (default for S7)
    # Note: Running on port 102 may require root privileges.
    # If you encounter permission errors, you can use a higher port, e.g., 1102.
    try:
        srv.start(tcp_port=102)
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
