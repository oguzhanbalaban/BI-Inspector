"""Kalıcı universe eşleme dosyası (CUID -> universe adı).

Bazı raporların universe adı ne belgenin içinde ne de arşivde okunabilir yerde
bulunur (yalnızca şifreli DP_DSL'de). Bu modül iki şey sağlar:

1. ÖĞRENME: Her analizde çözülen CUID -> ad eşleşmeleri kalıcı dosyaya yazılır;
   sonraki analizlerde (başka arşivlerde bile) otomatik kullanılır.
2. ELLE BESLEME: Hiçbir arşivde çözülemeyen universe'ler için kullanıcı, CMC'de
   CUID'i bulup dosyaya adı bir kez ekler — kalıcı olarak çözülür.

Dosya konumu: %APPDATA%/<kimlik.VERI_KLASORU>/universe_map.json
Biçim: { "<CUID>": "<universe adı>", ... }

WEBI_INSPECTOR_NO_UNIMAP=1 ortam değişkeni, testlerin deterministik kalması
için eşleme dosyasını tamamen devre dışı bırakır.
"""

from __future__ import annotations

import json
import os

from ..kimlik import VERI_KLASORU


def _map_path() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, VERI_KLASORU, "universe_map.json")


def _disabled() -> bool:
    return os.environ.get("WEBI_INSPECTOR_NO_UNIMAP") == "1"


def map_path() -> str:
    """Kullanıcıya gösterilecek dosya yolu."""
    return _map_path()


def load_map() -> dict[str, str]:
    if _disabled():
        return {}
    try:
        with open(_map_path(), encoding="utf-8") as f:
            data = json.load(f)
        return {str(k): str(v) for k, v in data.items() if v}
    except Exception:
        return {}


def save_learned(new_pairs: dict[str, str]) -> None:
    """Yeni öğrenilen eşleşmeleri dosyaya ekler (mevcut/elle girilenleri ezmez)."""
    if _disabled() or not new_pairs:
        return
    try:
        current = load_map()
        merged = {**new_pairs, **current}  # eldeki kayıtlar öncelikli
        if merged == current:
            return
        path = _map_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(merged, f, ensure_ascii=False, indent=1, sort_keys=True)
    except Exception:
        pass  # eşleme dosyası yazılamazsa analiz yine de sürer
