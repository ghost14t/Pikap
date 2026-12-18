"""
Pikap - Masaüstü Müzik Çalar
Giriş noktası (Entry Point).
Tek örnek koruması (QLocalServer/QLocalSocket), dosya açma ve hata günlüğü kurulumu.
"""

import sys
import os
import json
import logging
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from ui.main_window import MainWindow
from db import get_app_dir
from logger_setup import setup_logging, set_error_notifier

SINGLE_INSTANCE_KEY = "PikapSingleInstanceServer"
SUPPORTED_AUDIO_EXTS = {".mp3", ".flac", ".m4a", ".wav", ".ogg", ".opus", ".aac"}


def _filter_audio_args(argv) -> list[str]:
    files = []
    for arg in argv[1:]:
        try:
            p = Path(arg)
            if p.is_file() and p.suffix.lower() in SUPPORTED_AUDIO_EXTS:
                files.append(str(p.resolve()))
        except OSError:
            continue
    return files


def _notify_running_instance(files: list[str]) -> bool:
    """Çalışan Pikap örneği varsa dosya yollarını iletir ve True döndürür."""
    sock = QLocalSocket()
    sock.connectToServer(SINGLE_INSTANCE_KEY)
    if not sock.waitForConnected(350):
        return False
    payload = json.dumps({"files": files}, ensure_ascii=False).encode("utf-8")
    sock.write(payload)
    sock.flush()
    sock.waitForBytesWritten(500)
    sock.disconnectFromServer()
    return True


def load_stylesheet(app: QApplication):
    """styles.qss dosyasını okuyup uygulamaya uygular."""
    base_dir = Path(sys._MEIPASS) if hasattr(sys, "_MEIPASS") else Path(__file__).resolve().parent
    qss_path = base_dir / "styles.qss"
    if qss_path.exists():
        with open(qss_path, "r", encoding="utf-8") as f:
            app.setStyleSheet(f.read())


def main():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("com.pikap.player")
        except Exception:
            pass

    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "1"
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName("Pikap")
    app.setApplicationDisplayName("Pikap")
    app.setOrganizationName("Pikap")

    initial_files = _filter_audio_args(sys.argv)

    # Tek örnek koruması: ikinci açılışta mevcut pencereyi öne getir ve dosyaları ilet
    if _notify_running_instance(initial_files):
        sys.exit(0)

    base_dir = Path(sys._MEIPASS) if hasattr(sys, "_MEIPASS") else Path(__file__).resolve().parent
    icon_path = base_dir / "pikap.ico"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    setup_logging(get_app_dir())
    logger = logging.getLogger("pikap")

    load_stylesheet(app)

    # Anında açılış ekranı (Splash Screen)
    splash = None
    if "--no-splash" not in sys.argv and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
        try:
            from ui.splash_screen import PikapSplashScreen
            splash = PikapSplashScreen()
            splash.show()
            app.processEvents()
        except Exception:
            splash = None

    window = MainWindow(initial_files=initial_files)

    # Yakalanmamış hatalarda UI çökmeden küçük bildirim göster
    set_error_notifier(
        lambda msg: QTimer.singleShot(0, lambda m=msg: window.toast.show_message(m, 5000))
    )

    # Tek örnek dinleyicisini başlat
    QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
    local_server = QLocalServer(app)
    if local_server.listen(SINGLE_INSTANCE_KEY):
        def _on_new_connection():
            while local_server.hasPendingConnections():
                conn = local_server.nextPendingConnection()
                if conn and conn.waitForReadyRead(300):
                    raw = bytes(conn.readAll()).decode("utf-8", errors="replace")
                    try:
                        data = json.loads(raw)
                        incoming = data.get("files") or []
                    except Exception:
                        incoming = []
                    window.showNormal()
                    window.raise_()
                    window.activateWindow()
                    if incoming:
                        window.open_external_files(incoming)
                if conn:
                    conn.close()

        local_server.newConnection.connect(_on_new_connection)
    else:
        logger.warning("QLocalServer dinlenemedi: %s", local_server.errorString())

    window.show()
    if splash is not None:
        splash.finish_with_fade()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
