"""
Pikap - Windows Dosya İlişkilendirme (Open With / Çift Tıklama)
Yönetici izni gerektirmeden HKCU\\Software\\Classes altında .mp3, .flac, .m4a, .wav, .ogg, .opus, .aac
uzantılarını Pikap ile ilişkilendirir.
"""

import sys
from pathlib import Path

SUPPORTED_EXTS = [".mp3", ".flac", ".m4a", ".wav", ".ogg", ".opus", ".aac"]


def register_file_associations() -> bool:
    """Kullanıcı düzeyinde ses dosyası uzantılarını Pikap'a bağlar."""
    if sys.platform != "win32":
        return False
    try:
        import winreg
        if getattr(sys, "frozen", False):
            cmd = f'"{sys.executable}" "%1"'
            ico = f'"{sys.executable}",0'
        else:
            py = sys.executable
            main_py = str(Path(__file__).resolve().parent.parent / "main.py")
            cmd = f'"{py}" "{main_py}" "%1"'
            ico_file = Path(__file__).resolve().parent.parent / "pikap.ico"
            ico = f'"{ico_file}"' if ico_file.exists() else f'"{py}",0'

        prog_id = "Pikap.AudioFile"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, f"Software\\Classes\\{prog_id}") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "Pikap Ses Dosyası")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, f"Software\\Classes\\{prog_id}\\DefaultIcon") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, ico)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, f"Software\\Classes\\{prog_id}\\shell\\open\\command") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, cmd)

        for ext in SUPPORTED_EXTS:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, f"Software\\Classes\\{ext}") as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, prog_id)
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, f"Software\\Classes\\{ext}\\OpenWithProgids") as k:
                winreg.SetValueEx(k, prog_id, 0, winreg.REG_NONE, b"")

        # Windows Gezgini'ne değişikliği bildir
        try:
            import ctypes
            ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x0000, None, None)
        except Exception:
            pass
        return True
    except Exception:
        return False
