"""Qt diyalogları — eski Tk pencerelerinin karşılıkları.

Dördü de `base.Sheet` üstüne kurulu, yani dördü de aynı iki garantiyi verir:
gövde kaydırılır, komut çubuğu kaydırılmaz (bkz. `base`).

    settings.SettingsDialog      — SAP/Java dosya yolları
    unicontent.UniverseContentDialog — universe içeriğini CMS oturumuyla okuma
    lcmbiar.LcmbiarEditor        — .lcmbiar/.biar içeriği: listele, incele, çıkar
    unimap.UnimapEditor          — CUID → universe adı eşlemesi

Modüller BİLEREK tembel yüklenir: `parser.cms_download` ve `parser.wid` ağır
ve yalnız ilgili pencere açılınca gerekli; uygulamanın açılışını yavaşlatmasın.
"""

from __future__ import annotations

__all__ = [
    "SettingsDialog", "open_settings",
    "UniverseContentDialog",
    "LcmbiarEditor", "open_editor",
    "UnimapEditor", "open_unimap",
    "Sheet",
]


def __getattr__(name: str):
    if name in ("SettingsDialog", "open_settings"):
        from . import settings as _m
        return getattr(_m, name)
    if name == "UniverseContentDialog":
        from .unicontent import UniverseContentDialog
        return UniverseContentDialog
    if name in ("LcmbiarEditor", "open_editor"):
        from . import lcmbiar as _m
        return getattr(_m, name)
    if name in ("UnimapEditor", "open_unimap"):
        from . import unimap as _m
        return getattr(_m, name)
    if name == "Sheet":
        from .base import Sheet
        return Sheet
    raise AttributeError(name)
