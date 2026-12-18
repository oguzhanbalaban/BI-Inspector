"""Arayüz seçici — Qt (varsayılan) ya da klasik Tkinter.

NEDEN İKİSİ BİRDEN
    Yeni arayüz PySide6 (Qt 6) ile yazıldı. Qt 6 Windows 10/11'de sorunsuz
    çalışıyor ama bazı eski BO sunucularında (Windows Server 2012/2016, eski
    Visual C++ çalışma zamanı) açılmıyor. Uygulamanın bir BO sunucusunun
    konsolunda çalıştırılması ÇOK sık; orada hiç açılmayan bir arayüz
    kullanıcıyı işinden eder.

    Bu yüzden:
      • PySide6 varsa → Qt arayüzü (varsayılan)
      • PySide6 yoksa → sessizce klasik Tkinter arayüzü
      • `--klasik` bayrağı → her hâlükârda Tkinter

    Klasik arayüz silinmedi, küçültülmedi: tüm özellikleriyle duruyor.
"""

from __future__ import annotations

import os
import sys

from .kimlik import VERI_KLASORU

CLASSIC_FLAGS = ("--klasik", "--classic", "--tk")


def _log_dir() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, VERI_KLASORU)


def _note(text: str) -> None:
    """Arayüz seçimini kayda geçer — 'neden eski arayüz açıldı?' sorusu için."""
    try:
        os.makedirs(_log_dir(), exist_ok=True)
        with open(os.path.join(_log_dir(), "arayuz.log"), "w",
                  encoding="utf-8") as fh:
            fh.write(text + "\n")
    except OSError:
        pass
    if sys.stderr is not None:
        sys.stderr.write(text + "\n")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    classic = any(a in CLASSIC_FLAGS for a in args)

    if not classic:
        try:
            from .qtui.app import main as qt_main
        except ImportError as exc:
            _note(f"PySide6 bulunamadi, klasik arayuz aciliyor: {exc}")
        else:
            rest = [a for a in args if a not in CLASSIC_FLAGS]
            return int(qt_main([sys.argv[0], *rest]) or 0)

    from .ui import main as tk_main
    tk_main()
    return 0
