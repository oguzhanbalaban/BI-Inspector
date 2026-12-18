"""Ad karşılaştırma için metin normalizasyonu (Türkçeye duyarlı).

`lineage` ve `sqlrefs` ortak kullanır; ayrı dosyada olmasının sebebi ikisi
arasında döngüsel import oluşmaması.

**Türkçe tuzağı:** Python'un varsayılan `lower()`'ı `"İ"` için birleşik imli
`i̇` (i + combining dot), `"I"` için `i` üretir. Yani `"İSTANBUL".lower()`
ile `"İstanbul".lower()` eşleşir ama `"ILIK".lower()` ile `"ılık"` eşleşmez.
Bu yüzden önce Türkçe çiftler elle düzeltilir, sonra `lower()` çağrılır.
"""

from __future__ import annotations

import unicodedata

# Türkçe büyük→küçük eşlemesi (lower() öncesi uygulanır)
_TR_LOWER = str.maketrans({"İ": "i", "I": "ı"})
# Gevşek kıvırmada imler düşürülür
_TR_ASCII = str.maketrans({"ı": "i", "ş": "s", "ğ": "g", "ü": "u",
                           "ö": "o", "ç": "c", "â": "a", "î": "i", "û": "u"})


def fold(s: str) -> str:
    """Kesin eşleşme anahtarı — Türkçeye duyarlı küçük harf + boşluk sadeleştirme."""
    if not s:
        return ""
    return " ".join(s.translate(_TR_LOWER).lower().split())


def loose(s: str) -> str:
    """Gevşek anahtar — imleri de düşürür. YALNIZ 'olası' eşleşme için."""
    if not s:
        return ""
    t = fold(s).translate(_TR_ASCII)
    t = unicodedata.normalize("NFKD", t)
    return "".join(c for c in t if not unicodedata.combining(c))


def universe_key(s: str) -> str:
    """Universe adı/yolu → karşılaştırılabilir anahtar.

    `[Universes]/Kurum/Satis.unx`, `Satis.unx` ve `Satis`
    aynı anahtara iner.
    """
    if not s:
        return ""
    t = s.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    if t[-4:].lower() in (".unx", ".unv"):
        t = t[:-4]
    return fold(t)


def column_key(table: str, column: str) -> str:
    """`tablo.kolon` için karşılaştırma anahtarı."""
    return "%s.%s" % (fold(table), fold(column))
