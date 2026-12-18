"""Exe giriş noktası (PyInstaller).

Bu betik doğrudan `__main__` olarak çalıştırıldığından RELATIF import kullanmaz;
paketi mutlak (absolute) olarak içe aktarır. `python -m webi_inspector` için
ise src/webi_inspector/__main__.py kullanılır.
"""

import sys
import os

# Kaynaktan çalıştırmada src/ yolunu ekle (exe'de PyInstaller zaten hallediyor)
_src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
if os.path.isdir(_src) and _src not in sys.path:
    sys.path.insert(0, _src)


def _log_path() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    # Klasör adı BİLEREK eski adda (bkz. webi_inspector/kimlik.py): ayarlar
    # da orada durur. Paket içe aktarılamıyor olabilir; bu yüzden sabit
    # buraya elle yazıldı.
    return os.path.join(base, "WebiRaporAnaliz", "son_hata.log")


def _report_startup_failure(text: str) -> None:
    """Açılışta patlarsak hatayı diske yaz ve mümkünse ekranda göster.

    `--windowed` exe'de konsol yoktur (sys.stderr is None); önlem alınmazsa
    uygulama hiçbir iz bırakmadan kapanır ve "exe açılmıyor" denir.
    """
    path = _log_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    except OSError:
        path = "(log yazılamadı)"

    if sys.stderr is not None:
        sys.stderr.write(text)

    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "BI-Inspector — başlatılamadı",
            f"Uygulama açılırken hata oluştu:\n\n{text.strip().splitlines()[-1]}"
            f"\n\nAyrıntılı kayıt:\n{path}",
        )
        root.destroy()
    except Exception:  # noqa: BLE001 — tkinter de yoksa en azından log kaldı
        pass


def _run() -> int:
    import traceback

    try:
        from webi_inspector.gui import main
        return main()
    except SystemExit:
        raise
    except BaseException:  # noqa: BLE001 — açılış hatası sessizce yutulmasın
        _report_startup_failure(traceback.format_exc())
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(_run())
