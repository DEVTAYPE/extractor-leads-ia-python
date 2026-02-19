"""
Fase 7 -- Sistema de Logging Estructurado

Configura logging a dos destinos simultaneamente:
  - Consola (stdout): nivel INFO por defecto, DEBUG si verbose=True
  - Archivo de log:   nivel DEBUG siempre (para troubleshooting posterior)
                      ruta: logs/<run_id>.log

Un archivo de log por run. El run_id se genera en main.py con timestamp + keyword.

Uso:
    from src.logger_setup import setup_logging
    setup_logging(run_id="20260219_1430_dentistas", verbose=False)
"""

import logging
import os
import sys
from logging.handlers import RotatingFileHandler

# Carpeta de logs por defecto (relativa a la raiz del proyecto)
_LOGS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")

# Formato detallado para archivo
_FILE_FORMAT = "%(asctime)s [%(levelname)-8s] %(name)s: %(message)s"
_FILE_DATE   = "%Y-%m-%d %H:%M:%S"

# Formato compacto para consola
_CONSOLE_FORMAT = "%(asctime)s [%(levelname)s] %(message)s"
_CONSOLE_DATE   = "%H:%M:%S"

# Librerias ruidosas que se silencian en INFO
_QUIET_LIBS = ("httpx", "httpcore", "openai", "anthropic", "gspread",
               "urllib3", "asyncio", "charset_normalizer")


def setup_logging(
    run_id: str = "run",
    verbose: bool = False,
    log_dir: str | None = None,
) -> str:
    """
    Configura el sistema de logging para el run actual.

    Crea dos handlers:
      - StreamHandler (consola): INFO normal, DEBUG si verbose=True
      - FileHandler  (archivo):  DEBUG siempre, rota en 5 MB, max 3 backups

    Args:
        run_id:  Identificador unico del run (ej: "20260219_1430_dentistas").
                 Se usa como nombre del archivo de log.
        verbose: Si True, la consola muestra DEBUG ademas de INFO.
        log_dir: Carpeta donde guardar los logs. Default: logs/ en la raiz.

    Returns:
        Ruta del archivo de log creado.
    """
    if log_dir is None:
        log_dir = _LOGS_DIR

    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, f"{run_id}.log")

    # Limpiar handlers previos del root logger (evita duplicados en tests)
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(logging.DEBUG)

    # ── Handler de consola ────────────────────────────────────────────────────
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.DEBUG if verbose else logging.INFO)
    console_handler.setFormatter(
        logging.Formatter(_CONSOLE_FORMAT, datefmt=_CONSOLE_DATE)
    )
    root.addHandler(console_handler)

    # ── Handler de archivo ────────────────────────────────────────────────────
    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=5 * 1024 * 1024,   # 5 MB
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(
        logging.Formatter(_FILE_FORMAT, datefmt=_FILE_DATE)
    )
    root.addHandler(file_handler)

    # ── Silenciar librerias externas ─────────────────────────────────────────
    for lib in _QUIET_LIBS:
        logging.getLogger(lib).setLevel(logging.WARNING)

    logging.getLogger(__name__).info(
        f"Logging iniciado | run_id={run_id} | verbose={verbose} | "
        f"log_file={log_path}"
    )

    return log_path


def get_log_path(run_id: str, log_dir: str | None = None) -> str:
    """Retorna la ruta esperada del log file para un run_id dado."""
    if log_dir is None:
        log_dir = _LOGS_DIR
    return os.path.join(log_dir, f"{run_id}.log")
