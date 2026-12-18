"""SELECT/WHERE ifadelerinden `tablo.kolon` çıkarma — kolon düzeyi lineage.

Universe nesnesinin `select` alanı ham SQL'dir ve içinde SAP'ye özgü
`@`-fonksiyonları bulunur. Kolon düzeyinde etki analizi ("bu kolonu kaldırsam
ne kırılır?") bu ifadeler çözülmeden yapılamaz.

Çözülen `@`-fonksiyonları:

===================  ==========================================================
`@Select(K\\Nesne)`   Başka bir nesnenin SELECT'i — **özyinelemeli**, döngüye
                     karşı korumalı
`@Where(K\\Nesne)`    Başka bir nesnenin WHERE'i
`@Aggregate_Aware()` Toplama duyarlı ifade: BÜTÜN seçenekler taranır, çünkü
                     hangisinin kullanılacağı sorguya göre değişir; lineage
                     için hepsi bağımlılıktır
`@Prompt(...)`       Kullanıcı istemi — kolon taşımaz, adı ayrıca raporlanır
`@Variable('x')`     Oturum değişkeni — kolon taşımaz
`@Catalog/@Script`   Tanınır ama içeriği çözülmez ("çözülemedi" işaretlenir)
===================  ==========================================================

Tasarım kuralı: **ayrıştırılamayan SQL sessizce atılmaz.** Çözülemeyen her
`@Select` hedefi ve tanınmayan yapı `SelectAnalysis.unresolved` içinde döner,
böylece arayüz "çözülemedi" diyebilir — sessizce eksik kolon listesi vermek
yanlış güven verir.

Ayrıntı: `docs/YOL-HARITASI.md` madde 2.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from .textnorm import fold

# Özyineleme sınırı — kötü kurulmuş universe'lerde @Select zinciri uzayabilir
MAX_DEPTH = 12

# --------------------------------------------------------------- söz dizimi
# Tanımlayıcı: tırnaklı ("X"), köşeli ([X]), ters tırnaklı (`X`) ya da düz.
# Türkçe harfler de tanımlayıcıda geçebilir (sahada görülüyor).
_IDENT = r'(?:"[^"]+"|\[[^\]]+\]|`[^`]+`|[A-Za-z_ÇĞİÖŞÜçğıöşü][\w$ÇĞİÖŞÜçğıöşü]*)'
_REF = re.compile(
    r"(%s)\s*\.\s*(%s)(?:\s*\.\s*(%s))?" % (_IDENT, _IDENT, _IDENT))

# '...' metin sabitleri (kaçışlı '' dahil) — tarama öncesi düşürülür
_STR = re.compile(r"'(?:[^']|'')*'")
_COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)

# @Fonksiyon( ... ) — parantez dengesi elle sayılır, regex yetmez
_AT = re.compile(r"@(\w+)\s*\(", re.I)

# SQL'de tablo.kolon sanılabilecek ama kolon OLMAYAN önekler
_SAHTE_ONEK = {"dual"}


def _strip_literals(sql: str) -> str:
    """Metin sabitlerini ve yorumları boşlukla değiştirir (konumlar kaymasın)."""
    sql = _COMMENT.sub(" ", sql or "")
    return _STR.sub(" ", sql)


def _unquote(s: str) -> str:
    s = (s or "").strip()
    if len(s) >= 2 and s[0] in "\"[`" and s[-1] in "\"]`":
        return s[1:-1].strip()
    return s


# ------------------------------------------------------------------- veri
@dataclass(frozen=True)
class ColumnRef:
    """SQL içinde geçen bir `tablo.kolon` göndermesi."""

    table: str
    column: str
    qualifier: str = ""          # şema/sahip (üç parçalı yazımda)

    @property
    def key(self) -> str:
        return "%s.%s" % (fold(self.table), fold(self.column))

    def __str__(self) -> str:                       # pragma: no cover - gösterim
        return "%s.%s" % (self.table, self.column)


@dataclass
class SelectAnalysis:
    """Bir SELECT/WHERE ifadesinin çözümlemesi."""

    raw: str = ""
    resolved: str = ""                                  # @Select'ler açılmış hâli
    refs: list[ColumnRef] = field(default_factory=list)
    functions: list[str] = field(default_factory=list)  # geçen @-fonksiyonları
    prompts: list[str] = field(default_factory=list)    # @Prompt metinleri
    unresolved: list[str] = field(default_factory=list)  # çözülemeyenler

    @property
    def ok(self) -> bool:
        """Tamamı çözüldü mü? (kolon bulunmaması başarısızlık değildir —
        sabit ifadeli nesneler vardır.)"""
        return not self.unresolved

    @property
    def tables(self) -> list[str]:
        out: list[str] = []
        for r in self.refs:
            if r.table not in out:
                out.append(r.table)
        return out


# ------------------------------------------------------- @-fonksiyon açma
def _args(sql: str, acik: int) -> tuple[list[str], int]:
    """`acik` konumundaki '(' ile eşleşen ')' arasını virgülle böler.

    Tırnak içindeki virgül ve parantezler yok sayılır. (Bitiş konumu, kapanan
    parantezden SONRAKİ indeks olarak döner.)
    """
    derinlik, i, n = 0, acik, len(sql)
    parca, parcalar = [], []
    tirnak = None
    while i < n:
        c = sql[i]
        if tirnak:
            parca.append(c)
            if c == tirnak:
                tirnak = None
            i += 1
            continue
        if c in "'\"":
            tirnak = c
            parca.append(c)
        elif c == "(":
            derinlik += 1
            if derinlik > 1:
                parca.append(c)
        elif c == ")":
            derinlik -= 1
            if derinlik == 0:
                parcalar.append("".join(parca).strip())
                return [p for p in parcalar if p], i + 1
            parca.append(c)
        elif c == "," and derinlik == 1:
            parcalar.append("".join(parca).strip())
            parca = []
        else:
            parca.append(c)
        i += 1
    # Parantez kapanmamış — bozuk SQL
    parcalar.append("".join(parca).strip())
    return [p for p in parcalar if p], n


def _obj_map(objects: list[dict]) -> tuple[dict, dict]:
    """(`klasör\\ad` → nesne, `ad` → nesne) — @Select hedefini bulmak için."""
    tam: dict[str, dict] = {}
    ada: dict[str, list[dict]] = {}
    for o in objects or ():
        ad = o.get("name") or ""
        if not ad:
            continue
        klasor = o.get("folder") or ""
        tam.setdefault(fold((klasor + "\\" + ad) if klasor else ad), o)
        ada.setdefault(fold(ad), []).append(o)
    return tam, ada


def _bul(hedef: str, tam: dict, ada: dict) -> Optional[dict]:
    """`@Select(A\\B\\Nesne)` hedefini bulur; tam yol tutmazsa son parçaya bakar."""
    h = fold(hedef.replace("/", "\\").strip())
    if h in tam:
        return tam[h]
    son = h.rsplit("\\", 1)[-1]
    aday = ada.get(son) or []
    return aday[0] if len(aday) == 1 else None


def _expand(expr: str, maps: tuple[dict, dict], objects: list[dict],
            res: SelectAnalysis, depth: int, seen: set) -> str:
    """`expr`'i açıp METNİ döndürür; tanı bilgisi `res` üzerinde birikir.

    Ayrım bilinçli: özyineleme yalnız metin döndürür, `res.resolved`'a tek
    yerden (dıştaki `expand`) yazılır. Aksi hâlde iç çağrılar aynı parçayı
    hem `res`'e yazıp hem döndürüyor ve çözülmüş metin ikileniyordu.
    """
    if not expr:
        return ""
    if depth > MAX_DEPTH:
        res.unresolved.append("@Select zinciri %d kattan derin" % MAX_DEPTH)
        return expr

    tam, ada = maps
    cikti: list[str] = []
    i = 0
    for m in _AT.finditer(expr):
        if m.start() < i:
            continue
        cikti.append(expr[i:m.start()])
        ad = m.group(1).lower()
        etiket = "@" + m.group(1)
        args, son = _args(expr, m.end() - 1)
        i = son
        if etiket not in res.functions:
            res.functions.append(etiket)

        if ad in ("select", "where") and args:
            hedef = args[0]
            anahtar = fold(hedef)
            if anahtar in seen:
                res.unresolved.append("%s döngüsü: %s" % (etiket, hedef))
                continue
            o = _bul(hedef, tam, ada)
            if o is None:
                res.unresolved.append("%s(%s) — nesne bulunamadı" % (etiket, hedef))
                continue
            alt = o.get("select" if ad == "select" else "where") or ""
            seen.add(anahtar)
            cikti.append(" " + _expand(alt, maps, objects, res, depth + 1, seen) + " ")
            seen.discard(anahtar)
        elif ad == "aggregate_aware":
            # Hepsi bağımlılıktır: hangisinin seçileceği sorguya göre değişir
            for a in args:
                cikti.append(" " + _expand(a, maps, objects, res, depth + 1, seen) + " ")
        elif ad == "prompt":
            metin = _unquote(args[0]).strip("'") if args else ""
            if metin and metin not in res.prompts:
                res.prompts.append(metin)
            cikti.append(" :istem ")           # kolon taşımaz, yer tutucu
        elif ad == "variable":
            cikti.append(" :degisken ")
        else:
            # @Catalog / @Script / bilinmeyen — içeriği güvenle çözülemez
            res.unresolved.append("%s çözülemedi" % etiket)

    cikti.append(expr[i:])
    return "".join(cikti)


def object_maps(objects: list[dict]) -> tuple[dict, dict]:
    """`@Select` hedef aramasında kullanılan haritaları bir kez kurar.

    ÖNEMLİ — başta bu harita her `analyze()` çağrısında yeniden kuruluyordu.
    Universe başına *nesne sayısı kadar* çağrı yapıldığı için maliyet nesne
    sayısının KARESİ oluyordu: 3 200 nesnede indeks kurma 6,6 sn sürüyor,
    36 000 nesnede pratikte bitmiyordu. Çağıran tarafın haritayı universe
    başına bir kez kurup geçmesi bunu doğrusala indirir.
    """
    return _obj_map(objects)


def expand(expr: str, objects: list[dict],
           maps: Optional[tuple[dict, dict]] = None) -> SelectAnalysis:
    """`@`-fonksiyonlarını açar ve çözümlemeyi döndürür.

    `objects`: universe'ün business layer nesneleri (`UniverseInfo.objects`).
    `maps`: `object_maps(objects)` sonucu. Aynı universe'ün çok sayıda nesnesi
    çözümlenecekse bir kez kurup geçin (bkz. `object_maps`).
    """
    res = SelectAnalysis(raw=expr or "")
    res.resolved = _expand(expr or "", maps or _obj_map(objects),
                           objects, res, 0, set())
    return res


# ------------------------------------------------------------ kolon çıkarma
def extract_columns(sql: str) -> list[ColumnRef]:
    """SQL metninden `tablo.kolon` göndermelerini çıkarır (sıra korunur)."""
    temiz = _strip_literals(sql or "")
    out: list[ColumnRef] = []
    gorulen: set[tuple[str, str, str]] = set()
    for m in _REF.finditer(temiz):
        a, b, c = m.group(1), m.group(2), m.group(3)
        if c:                       # şema.tablo.kolon
            qual, tablo, kolon = _unquote(a), _unquote(b), _unquote(c)
        else:                       # tablo.kolon
            qual, tablo, kolon = "", _unquote(a), _unquote(b)
        if not tablo or not kolon:
            continue
        if fold(tablo) in _SAHTE_ONEK:
            continue
        anahtar = (fold(qual), fold(tablo), fold(kolon))
        if anahtar in gorulen:
            continue
        gorulen.add(anahtar)
        out.append(ColumnRef(table=tablo, column=kolon, qualifier=qual))
    return out


def analyze(expr: str, objects: list[dict],
            maps: Optional[tuple[dict, dict]] = None) -> SelectAnalysis:
    """`@`-fonksiyonlarını açıp kolon göndermelerini çıkarır.

    Toplu çözümlemede `maps=object_maps(objects)` geçin — yoksa maliyet
    universe nesne sayısının karesi olur.
    """
    res = expand(expr, objects, maps)
    res.refs = extract_columns(res.resolved)
    return res


def cross_check(res: SelectAnalysis, mapping: str = "", lineage: str = "") -> list[str]:
    """SDK'nın `getMapping()`/`getLineage()` çıktısıyla çapraz doğrular.

    Yol haritası madde B: bu alanlar zaten okunuyordu ama hiç kullanılmıyordu.
    SQL'den çıkardığımız kolonlarla karşılaştırıp SDK'nın bildiği ama bizim
    bulamadığımız göndermeleri döndürür — ayrıştırıcının kör noktaları.
    """
    bizim = {r.key for r in res.refs}
    eksik: list[str] = []
    for kaynak in (mapping or "", lineage or ""):
        for r in extract_columns(kaynak):
            if r.key not in bizim and str(r) not in eksik:
                eksik.append(str(r))
    return eksik
