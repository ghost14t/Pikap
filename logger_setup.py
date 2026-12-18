"""
Pikap - Merkezi Hata Günlüğü (Crash & Error Logging)
%APPDATA%/Pikap/logs/pikap.log (veya taşınabilir modda veri_klasörü/logs/pikap.log) altına
dönen günlük yazar ve yakalanmamış istisnaları kaydeder.
"""

import sys
import logging
import threading
import subprocess
from pathlib import Path
from logging.handlers import RotatingFileHandler

_LOGGER_INITIALIZED = False
_LOG_FILE_PATH: Path | None = None
_ERROR_NOTIFIER = None


def set_error_notifier(callback):
    """Yakalanmamış hatalarda kullanıcıya küçük bildirim göstermek için geri çağırma atar."""
    global _ERROR_NOTIFIER
    _ERROR_NOTIFIER = callback


def setup_logging(app_dir: Path) -> Path:
    """Merkezi loglama ve global exception hook kurulumunu yapar."""
    global _LOGGER_INITIALIZED, _LOG_FILE_PATH

    log_dir = app_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "pikap.log"
    _LOG_FILE_PATH = log_file

    if _LOGGER_INITIALIZED:
        return log_file

    logger = logging.getLogger("pikap")
    logger.setLevel(logging.INFO)

    handler = RotatingFileHandler(
        str(log_file), maxBytes=1 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler.setFormatter(formatter)
    logger.addHandler(handler)

    def _excepthook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        logger.critical("Yakalanmamış uygulama hatası!", exc_info=(exc_type, exc_value, exc_tb))
        if _ERROR_NOTIFIER:
            try:
                _ERROR_NOTIFIER(f"Beklenmeyen hata: {exc_value}")
            except Exception:
                pass

    def _thread_excepthook(args):
        logger.error(
            f"Thread hatası ({args.thread.name if args.thread else 'unknown'}):",
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )
        if _ERROR_NOTIFIER:
            try:
                _ERROR_NOTIFIER(f"Arka plan hatası: {args.exc_value}")
            except Exception:
                pass

    sys.excepthook = _excepthook
    threading.excepthook = _thread_excepthook

    _LOGGER_INITIALIZED = True
    logger.info("Pikap başlatıldı.")
    return log_file


def get_log_file_path() -> Path | None:
    return _LOG_FILE_PATH


def open_logs_folder(app_dir: Path):
    """Hata günlüğü klasörünü veya dosyasını Windows Gezgini'nde açar."""
    log_dir = app_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "pikap.log"
    if sys.platform == "win32":
        if log_file.exists():
            subprocess.Popen(f'explorer /select,"{log_file}"')
        else:
            subprocess.Popen(f'explorer "{log_dir}"')
