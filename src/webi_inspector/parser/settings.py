"""Kalıcı uygulama ayarları — özellikle SAP/Java dosya yolları.

Farklı sunucularda BOE kurulumu farklı yerlerde olabilir. Otomatik arama
başarısız olduğunda kullanıcı bu yolları Ayarlar ekranından girer; buraya
yazılır ve sonraki çalıştırmalarda otomatik kullanılır.

Öncelik sırası (tespit fonksiyonlarında):
    1) Bu dosyadaki kullanıcı ayarı
    2) Ortam değişkeni (BOE_JAVA_EXE, BOE_JAVA_LIB, LCM_CLI, BOE_HOME…)
    3) Otomatik arama (bilinen kurulum yolları)

Dosya: %APPDATA%/<kimlik.VERI_KLASORU>/settings.json
"""

from __future__ import annotations

import json
import os

from ..kimlik import VERI_KLASORU

# anahtar -> (etiket, açıklama, tür)  — Ayarlar ekranı bunu kullanır
PATH_KEYS = [
    ("lcm_cli", "lcm_cli.bat",
     r"Promotion Management CLI. Genelde <BOE>\win64_x64\scripts\lcm_cli.bat",
     "file"),
    ("java_exe", "java.exe",
     r"BOE gömülü SAP JVM: <BOE>\win64_x64\sapjvm\bin\java.exe (Java 8)",
     "file"),
    ("boe_java_lib", "BOE Java SDK klasörü",
     r"cesession.jar'ın bulunduğu klasör: <BOE>\java\lib",
     "dir"),
    ("boe_home", "BOE kurulum kökü",
     r"Örn. C:\Program Files (x86)\SAP BusinessObjects\SAP BusinessObjects Enterprise XI 4.0",
     "dir"),
    ("export_dir", "Varsayılan indirme klasörü",
     "CMS'ten indirilen LCMBIAR dosyalarının varsayılan hedefi",
     "dir"),
    ("sl_sdk_lib", "Semantic Layer SDK klasörü",
     "com.sap.sl.sdk.authoring.jar'ın bulunduğu klasör "
     "(universe tablo/kolon okumak için)",
     "dir"),
]

_CACHE: dict | None = None


def settings_path() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, VERI_KLASORU, "settings.json")


def load() -> dict:
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    try:
        with open(settings_path(), encoding="utf-8") as f:
            _CACHE = json.load(f)
    except Exception:
        _CACHE = {}
    return _CACHE


def save(data: dict) -> tuple[bool, str]:
    global _CACHE
    try:
        p = settings_path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
        _CACHE = dict(data)
        return True, p
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def get(key: str, default: str = "") -> str:
    v = load().get(key, default)
    return v.strip() if isinstance(v, str) else default


def get_path(key: str) -> str | None:
    """Ayarlanmış yolu döndürür — yalnızca gerçekten varsa."""
    v = get(key)
    return v if v and os.path.exists(v) else None


def reload() -> None:
    global _CACHE
    _CACHE = None
