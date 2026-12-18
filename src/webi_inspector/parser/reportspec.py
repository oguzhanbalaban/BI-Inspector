"""Rapor içi katman: değişkenler, formüller ve nesnelerin fiilen kullanımı.

Yol haritası madde D. Bugüne kadar yalnız **sorgu** katmanı okunuyordu: hangi
rapor hangi universe nesnesini *çekiyor*. Oysa bir nesne sorguda çekilip
raporda hiç kullanılmıyor olabilir ("ölü nesne"), ya da doğrudan değil bir
**değişken** üzerinden kullanılıyor olabilir. Bu modül o katmanı açar.

Biçim tersine mühendislikle çıkarıldı; dayanak `tests/samples` içindeki gerçek
`.wid` dosyasıdır (ölçüm notları aşağıda):

``Data/C3/Document_WDMGraph``
    Nesne adının hemen ardından **küp kodu** gelir: ``C1.L2``. 164 nesne için
    birebir eşleşme ölçüldü.

``Data/C3/DATAPROVIDERS/DP<k>/DP_Generic``
    Akışın sonunda nesne adının ardından **veri sağlayıcı kodu** gelir:
    ``DP0.DO5``. Kod tek baytlı (ASCII), ad UTF-16LE'dir.

``Data/RE/DOCSPEC``
    Rapor yapısı (sekmeler, bloklar). Bloklarda kullanılan nesnelere bu
    kodlarla gönderme yapılır — yani **fiilen kullanılan** nesneler burada
    görünür. Ölçüm: 178 ``DPn.DOm`` + 20 ``Cn.Lm`` göndermesi.

``Data/C3/DocumentVariable``
    Değişken adı, ardından **belirteçli formül** (``qMr$s2$f301$…``). Formül
    içindeki ``oC1.L2`` / ``oDP1.DO34`` parçaları nesne göndermeleridir.
    Formülün tamamı çözülmez (belirteç sözlüğü elimizde yok) — **gönderme**
    çıkarmak lineage için yeterlidir ve çözülemeyen kısım uydurulmaz.

Kural: kodu çözemezsek **atmıyoruz**; ham kod `unresolved` olarak taşınır.

Çözülemeyen kodlar hakkında (2026-08-29'da ölçüldü)
---------------------------------------------------
Depodaki gerçek örnekte WDMGraph'ın **145 kodunun tamamı** çözülüyor. Buna
karşılık `DOCSPEC` ve değişken formülleri, WDMGraph'ta **hiç kaydı olmayan**
birkaç küp koluna gönderme yapıyor (ölçülen: ``C1.L2``, ``C1.L3``, ``C1.L5``,
``C1.L69``, ``C2.L1`` — beş kod).

Bunlar **ayrıştırma hatası değil**: o kolonların adı WDMGraph sözlüğünde
bulunmuyor. En olası aday rapor değişkenlerinin kendi küp kolonlarıdır
(değişkenler de küpte bir kolon işgal eder), ama bu **kanıtlanmadı**: raporda
4 değişken var, çözülemeyen ise 5 kod — sayı tutmuyor, dolayısıyla
"hepsi değişkendir" denemez. Birleştirilmiş boyutlar (merged dimensions) ve
gizli/sistem kolonları da aday.

`DocumentVariable` akışı değişkenin **kendi** küp kimliğini taşımıyor (kayıt
dizisi: ad · formül · yerelleştirilmiş ad), bu yüzden eşleme kurulamıyor.
Kurulabilmesi için kimliği taşıyan başka bir akış bulunmalı.

Sonuç olarak bu kodlar `unresolved` içinde ham hâlleriyle bildirilir; ad
uydurulmaz.
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field

# Nesne göndermeleri: C<küp>.L<sıra> ya da DP<sağlayıcı>.DO<sıra>
# NOT: formüllerde ve DOCSPEC'te kod bir "o" önekiyle geçer (`oDP1.DO34`,
# `oC1.L2`). Baş tarafta `\b` kullanılamaz — `oDP0` içinde DP'den önce sözcük
# sınırı yoktur ve desen hiç tutmaz. Önek isteğe bağlı kabul edilir.
#
# NUMARALAR ONALTILIKTIR, küçük harfle (kod denetimi K5, 18.12.2026 — depodaki
# örnek raporda ölçüldü: `DP0.DO5 … DO9, DOa … DOf, DO10, DO11` kesintisiz;
# sağlayıcı dizinleri `DPa`, `DP1c`). Eski desen yalnız rakam kabul ediyordu:
# aynı raporda 105 koddan yalnız 59'unu buluyor, 41 nesne yanlışlıkla
# "raporda kullanılmıyor" çıkıyordu.
#
# Büyük harf bilerek kabul EDİLMEZ: `C1.L22H`, `C1.L49X` gibi diziler
# ölçüldü ve bunlarda harf kodun parçası değil, ardından gelen belirteçtir.
# Sondaki olumsuz bakış kodun bir harf/rakamla SÜRMEDİĞİNİ şart koşar; böyle
# diziler eskisi gibi hiç eşleşmez (uydurma kod üretilmez).
_ON = "[0-9a-f]+"
_CODE = re.compile(
    r"(?<![0-9A-Za-z_.])o?(C%s\.L%s|DP%s\.DO%s)(?![0-9A-Za-z_])"
    % (_ON, _ON, _ON, _ON))

# Uzunluk önekli UTF-16LE ad kayıtlarında kabul edilebilir karakterler.
# Denetim karakteri içeren çözümler kayıt sınırının kaymış olduğunu gösterir.
_KOTU = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


@dataclass
class ReportVariable:
    """Rapor içinde tanımlı bir değişken (formül)."""

    name: str
    formula: str = ""
    #: Formülün dayandığı nesneler — çözülebilenler ad olarak
    refs: list[str] = field(default_factory=list)
    #: Çözülemeyen ham kodlar (ör. başka veri sağlayıcıya gönderme)
    unresolved: list[str] = field(default_factory=list)


def _lp_strings(data: bytes, min_len: int = 2,
                max_len: int = 8000) -> list[tuple[int, str]]:
    """`<u32 uzunluk><UTF-16LE metin>` kayıtlarını (konum, metin) olarak toplar.

    Ham baytta düz metin araması Türkçe harflerde (``ı`` = 31 01) bölünüyordu;
    bu yüzden uzunluk öneki okunur. Yanlış hizalanan çözümler denetim
    karakterinden anlaşılıp elenir.
    """
    out: list[tuple[int, str]] = []
    n = len(data)
    p = 0
    while p + 4 <= n:
        ln = struct.unpack_from("<I", data, p)[0]
        if min_len <= ln <= max_len and p + 4 + ln * 2 <= n:
            try:
                s = data[p + 4: p + 4 + ln * 2].decode("utf-16le")
            except UnicodeDecodeError:
                p += 1
                continue
            if s and not _KOTU.search(s):
                out.append((p + 4, s))
                p += 4 + ln * 2
                continue
        p += 1
    return out


def _code_map(data: bytes, ascii_codes: bool) -> dict[str, str]:
    """Kod → nesne adı. Kod, adın HEMEN ARDINDAN gelir (ölçülmüş desen)."""
    metin = data.decode("latin1", "replace") if ascii_codes else \
        data.decode("utf-16le", "replace")
    # Nesne adları kısadır. Sınırı dar tutmak şart: uzun bir yanlış-pozitif
    # kayıt kabul edilirse tarayıcı onun boyu kadar ileri atlar ve ardındaki
    # gerçek ad kayıtlarını yutar (bu yüzden 19 kod eşleşmeden kalıyordu).
    adlar = _lp_strings(data, max_len=300)
    if not adlar:
        return {}
    konumlar = [k for k, _ in adlar]

    out: dict[str, str] = {}
    for m in _CODE.finditer(metin):
        # Kodun bayt cinsinden konumu (UTF-16'da karakter başı 2 bayt)
        bayt = m.start() if ascii_codes else m.start() * 2
        # Koddan ÖNCE gelen en yakın ad kaydı
        i = _bisect(konumlar, bayt)
        while i > 0:
            i -= 1
            ad = adlar[i][1]
            if _CODE.fullmatch(ad) or ad == "_NoLocale_":
                continue          # kodun kendisi ya da yer tutucu — bir geri git
            out.setdefault(m.group(1), ad.strip())
            break
    return out


def _bisect(sorted_list: list[int], x: int) -> int:
    lo, hi = 0, len(sorted_list)
    while lo < hi:
        orta = (lo + hi) // 2
        if sorted_list[orta] < x:
            lo = orta + 1
        else:
            hi = orta
    return lo


def cube_codes(wdmgraph: bytes) -> dict[str, str]:
    """`C1.L2` → nesne adı (Document_WDMGraph akışından)."""
    return _code_map(wdmgraph, ascii_codes=False)


def provider_codes(dp_generic: bytes) -> dict[str, str]:
    """`DP0.DO5` → nesne adı (DP_Generic akışından)."""
    return _code_map(dp_generic, ascii_codes=True)


def used_codes(docspec: bytes) -> set[str]:
    """DOCSPEC'te (rapor blokları) gönderme yapılan nesne kodları."""
    out: set[str] = set()
    for metin, in ((docspec.decode("latin1", "replace"),),
                   (docspec.decode("utf-16le", "replace"),)):
        out.update(m.group(1) for m in _CODE.finditer(metin))
    return out


def parse_variables(document_variable: bytes,
                    codes: dict[str, str] | None = None) -> list[ReportVariable]:
    """DocumentVariable akışından değişkenleri çıkarır.

    Kayıt deseni (ölçüldü): ``<ad>`` … ``<formül>`` … ``_NoLocale_`` … ``<ad>``
    Formül belirteçli bir dizedir ve ``q`` ile başlar (``qMr$s2$f301$…``).
    Belirteç sözlüğü elimizde olmadığı için formül metni **olduğu gibi**
    saklanır; lineage için gereken nesne göndermeleridir ve onlar çözülür.
    """
    codes = codes or {}
    kayitlar = [s for _p, s in _lp_strings(document_variable)
                if s and s != "_NoLocale_"]

    out: list[ReportVariable] = []
    bekleyen_ad: str | None = None
    for s in kayitlar:
        if s.startswith("q") and "$" in s:
            # Formül — kendinden önceki ad bu değişkene aittir
            if bekleyen_ad is None:
                continue
            v = ReportVariable(name=bekleyen_ad, formula=s)
            for m in _CODE.finditer(s):
                kod = m.group(1)
                ad = codes.get(kod)
                if ad and ad not in v.refs:
                    v.refs.append(ad)
                elif not ad and kod not in v.unresolved:
                    v.unresolved.append(kod)
            out.append(v)
            bekleyen_ad = None
        elif not _CODE.fullmatch(s):
            bekleyen_ad = s
    return out
