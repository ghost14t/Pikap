"""
Pikap - Windows EXE İndirici & Kurucu (Pikap Downloader)
GitHub Releases üzerinden en güncel Pikap.exe sürümünü indirir,
%LOCALAPPDATA%/Pikap/Pikap.exe konumuna kurar ve Masaüstü kısayolu oluşturur.
"""

import json
import os
import ssl
import subprocess
import sys
import urllib.request
from pathlib import Path

from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QProgressBar, QMessageBox
)
from PySide6.QtCore import Qt, QThread, Signal

GITHUB_REPO = "ghost14t/Pikap"
APP_NAME = "Pikap"
ASSET_NAME = "Pikap.exe"


def _ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    try:
        import certifi
        ctx.load_verify_locations(certifi.where())
    except Exception:
        pass
    return ctx


def _create_desktop_shortcut(target_exe: Path):
    desktop = Path.home() / "Desktop"
    if not desktop.exists():
        desktop = Path(os.path.expandvars(r"%USERPROFILE%\Desktop"))
    lnk = desktop / f"{APP_NAME}.lnk"
    ps = (
        f'$ws = New-Object -ComObject WScript.Shell; '
        f'$s = $ws.CreateShortcut("{lnk}"); '
        f'$s.TargetPath = "{target_exe}"; '
        f'$s.WorkingDirectory = "{target_exe.parent}"; '
        f'$s.IconLocation = "{target_exe},0"; '
        f'$s.Save()'
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


class DownloadThread(QThread):
    status_changed = Signal(str)
    progress_changed = Signal(int, str)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, repo: str, target_exe: Path):
        super().__init__()
        self.repo = repo.strip().strip("/")
        self.target_exe = target_exe
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def _resolve_url(self) -> tuple[str, str]:
        api_url = f"https://api.github.com/repos/{self.repo}/releases/latest"
        req = urllib.request.Request(
            api_url,
            headers={"User-Agent": "PikapDownloader/1.0", "Accept": "application/vnd.github+json"},
        )
        with urllib.request.urlopen(req, timeout=15, context=_ssl_context()) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        tag = data.get("tag_name") or "latest"
        for asset in data.get("assets", []):
            if str(asset.get("name", "")).lower() == ASSET_NAME.lower():
                return asset["browser_download_url"], tag
        return f"https://github.com/{self.repo}/releases/latest/download/{ASSET_NAME}", tag

    def run(self):
        part_path = self.target_exe.with_suffix(".exe.part")
        try:
            self.status_changed.emit("En güncel sürüm kontrol ediliyor…")
            url, tag = self._resolve_url()
            self.status_changed.emit(f"İndiriliyor: {APP_NAME} ({tag})…")
            self.target_exe.parent.mkdir(parents=True, exist_ok=True)

            req = urllib.request.Request(url, headers={"User-Agent": "PikapDownloader/1.0"})
            with urllib.request.urlopen(req, timeout=30, context=_ssl_context()) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                downloaded = 0
                with open(part_path, "wb") as f:
                    while True:
                        if self._cancel:
                            raise RuntimeError("İndirme kullanıcı tarafından iptal edildi.")
                        chunk = resp.read(256 * 1024)
                        if not chunk:
                            break
                        f.write(chunk)
                        downloaded += len(chunk)
                        if total > 0:
                            pct = min(100, int((downloaded / total) * 100))
                            self.progress_changed.emit(
                                pct,
                                f"{downloaded / (1024*1024):.1f} MB / {total / (1024*1024):.1f} MB  (%{pct})",
                            )
                        else:
                            self.progress_changed.emit(0, f"{downloaded / (1024*1024):.1f} MB indirildi…")

            if self.target_exe.exists():
                try:
                    self.target_exe.unlink()
                except OSError:
                    pass
            part_path.replace(self.target_exe)
            _create_desktop_shortcut(self.target_exe)
            self.finished_ok.emit(str(self.target_exe))
        except Exception as e:
            if part_path.exists():
                try:
                    part_path.unlink()
                except OSError:
                    pass
            self.failed.emit(str(e))


class PikapDownloaderWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Pikap İndirici & Kurucu")
        self.setFixedSize(480, 300)
        self.install_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / APP_NAME
        self.target_exe = self.install_dir / ASSET_NAME
        self._worker: DownloadThread | None = None

        self.setStyleSheet("""
            QWidget { background-color: #0E0E10; color: #F5F5F7; font-family: "Segoe UI", sans-serif; }
            QLineEdit {
                background-color: #1B1B1F; border: 1px solid rgba(255,255,255,0.14);
                border-radius: 8px; padding: 7px 10px; color: #FFFFFF; font-size: 13px;
            }
            QLineEdit:focus { border-color: #FF4D5E; }
            QProgressBar {
                background-color: #1B1B1F; border: none; border-radius: 5px; height: 10px;
            }
            QProgressBar::chunk { background-color: #FF4D5E; border-radius: 5px; }
        """)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 22)
        lay.setSpacing(10)

        lbl_title = QLabel("Pikap — Masaüstü Müzik Çalar", self)
        lbl_title.setStyleSheet("font-size: 18px; font-weight: 800; color: #FFFFFF;")
        lay.addWidget(lbl_title)

        lbl_sub = QLabel("En güncel Pikap.exe sürümünü GitHub Releases üzerinden indirir ve kurar.", self)
        lbl_sub.setStyleSheet("font-size: 12px; color: #A1A1AA;")
        lbl_sub.setWordWrap(True)
        lay.addWidget(lbl_sub)

        repo_row = QHBoxLayout()
        lbl_r = QLabel("GitHub Repo:", self)
        lbl_r.setStyleSheet("font-size: 12px; font-weight: 700; color: #A1A1AA;")
        repo_row.addWidget(lbl_r)
        self.input_repo = QLineEdit(GITHUB_REPO, self)
        self.input_repo.setPlaceholderText("kullaniciadi/Pikap")
        repo_row.addWidget(self.input_repo, stretch=1)
        lay.addLayout(repo_row)

        self.lbl_status = QLabel(f"Kurulum konumu: {self.install_dir}", self)
        self.lbl_status.setStyleSheet("font-size: 12px; color: #D4D4D8;")
        lay.addWidget(self.lbl_status)

        self.bar = QProgressBar(self)
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        lay.addWidget(self.bar)

        self.lbl_detail = QLabel("Başlamak için 'İndir ve Kur' butonuna tıklayın.", self)
        self.lbl_detail.setStyleSheet("font-size: 11.5px; color: #71717A;")
        lay.addWidget(self.lbl_detail)

        lay.addStretch()

        btn_row = QHBoxLayout()
        self.btn_install = QPushButton("İndir ve Kur", self)
        self.btn_install.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_install.setStyleSheet(
            "QPushButton { background: #FF4D5E; color: #FFFFFF; border: none; border-radius: 8px; "
            "font-size: 13px; font-weight: 700; padding: 9px 20px; }"
            "QPushButton:hover { background: #E03E4E; }"
            "QPushButton:disabled { background: #32323A; color: #71717A; }"
        )
        self.btn_install.clicked.connect(self._start)
        btn_row.addWidget(self.btn_install)

        self.btn_launch = QPushButton("Pikap'ı Başlat", self)
        self.btn_launch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_launch.setEnabled(False)
        self.btn_launch.setStyleSheet(
            "QPushButton { background: #10B981; color: #FFFFFF; border: none; border-radius: 8px; "
            "font-size: 13px; font-weight: 700; padding: 9px 18px; }"
            "QPushButton:disabled { background: #232328; color: #52525B; }"
        )
        self.btn_launch.clicked.connect(self._launch)
        btn_row.addWidget(self.btn_launch)

        btn_row.addStretch()
        self.btn_close = QPushButton("Kapat", self)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setStyleSheet(
            "QPushButton { background: #1B1B1F; color: #A1A1AA; border: 1px solid rgba(255,255,255,0.10); "
            "border-radius: 8px; font-size: 12.5px; padding: 9px 14px; }"
        )
        self.btn_close.clicked.connect(self.close)
        btn_row.addWidget(self.btn_close)
        lay.addLayout(btn_row)

    def _start(self):
        repo = self.input_repo.text().strip()
        if "/" not in repo:
            QMessageBox.warning(self, "Geçersiz Repo", "Lütfen 'kullaniciadi/Pikap' biçiminde girin.")
            return
        self.btn_install.setEnabled(False)
        self.bar.setValue(0)
        self._worker = DownloadThread(repo, self.target_exe)
        self._worker.status_changed.connect(self.lbl_status.setText)
        self._worker.progress_changed.connect(lambda p, d: (self.bar.setValue(p), self.lbl_detail.setText(d)))
        self._worker.finished_ok.connect(self._on_done)
        self._worker.failed.connect(self._on_fail)
        self._worker.start()

    def _on_done(self, path_str: str):
        self.bar.setValue(100)
        self.lbl_status.setText("Kurulum tamamlandı! Masaüstü kısayolu oluşturuldu.")
        self.lbl_detail.setText(path_str)
        self.btn_launch.setEnabled(True)
        self.btn_install.setEnabled(True)
        self.btn_install.setText("Yeniden İndir")

    def _on_fail(self, msg: str):
        self.lbl_status.setText("İndirme başarısız oldu.")
        self.lbl_detail.setText(msg[:90])
        self.btn_install.setEnabled(True)
        QMessageBox.critical(self, "Pikap İndirici Hatası", f"İndirme tamamlanamadı:\n{msg}")

    def _launch(self):
        if self.target_exe.exists():
            subprocess.Popen([str(self.target_exe)], cwd=str(self.install_dir))
            self.close()

    def closeEvent(self, event):
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    win = PikapDownloaderWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
