"""Lineage — rapor nesnesi ↔ universe nesnesi eşlemesi ve tersine indeks.

Bu modül, uygulamayı bir **envanter** aracından **lineage** aracına geçiren
kayıp halkayı kurar: rapor tarafındaki `WebiObject` ile universe tarafındaki
business layer nesnesi (`UniverseInfo.objects` sözlükleri) burada eşleştirilir.

Zincir:

    DB tablo.kolon → universe nesnesi → sorgu nesnesi → rapor → sekme → klasör
                          ^^^^^^^^^^^^^^^^^^^^^^^^^^^
                          bu modülün kurduğu bağ

Tasarım kuralları:

* **Saf fonksiyon.** Tk'ye ya da dosya sistemine bağımlı değil; yalnız
  `models` veri sınıflarını alır, veri döndürür. Böylece test edilebilir.
* **Uydurma eşleşme, eksik eşleşmeden kötüdür.** Her eşleşme bir *kesinlik*
  derecesi taşır (`KESIN` / `OLASI`) ve eşleşmeyenler gerekçesiyle raporlanır.
  Eşleşmeyen nesne başlı başına bir bulgudur: silinmiş ya da yeniden
  adlandırılmış universe nesnesini kullanan rapor.
* **Türkçe karakter tuzağı.** `"İ".lower()` Python'da birleşik imli `i̇`
  üretir, `"I".lower()` ise `i`. Bu yüzden iki aşamalı normalizasyon var:
  önce Türkçeye duyarlı kıvırma (kesin eşleşme), sonra imleri düşüren
  gevşek kıvırma (yalnız *olası* eşleşme).

Ayrıntı ve gerekçe: `docs/YOL-HARITASI.md` madde 1.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Optional

from . import sqlrefs
from .models import AnalysisResult, Report, Query, UniverseInfo, WebiObject
from .textnorm import column_key, fold, loose, universe_key   # yeniden dışa verilir

# --------------------------------------------------------------- kesinlik
KESIN = "kesin"
OLASI = "olası"
YOK = "yok"

# Eşleşme gerekçeleri (arayüz bunları doğrudan gösterir)
R_IDENTIFIER = "identifier birebir"
R_AD = "ad birebir"
R_AD_COK = "aynı adda birden çok nesne"
R_AD_GEVSEK = "yalnız harf normalizasyonuyla"
R_UNIVERSE_YOK = "universe arşivde bulunamadı"
# Sorgu HİÇBİR universe adı taşımıyor: serbest SQL (free-hand SQL), Excel,
# BEx ya da başka bir sağlayıcı. Bunu "universe bulunamadı" saymak yanlış
# teşhistir — ortada kayıp bir universe yok, rapor anlam katmanını hiç
# kullanmıyor. İkisi ekipte çok farklı işler doğurur: biri "universe'ü
# arşive ekle", öbürü "bu rapor yönetişim dışı, kimse izini süremez".
R_UNIVERSE_KULLANMIYOR = "sorgu universe kullanmıyor (serbest SQL / dış kaynak)"
R_ICERIK_YOK = "universe içeriği okunmamış"
R_BULUNAMADI = "universe'te bu adda nesne yok"


# ------------------------------------------------------------------ veri
@dataclass
class ObjectMatch:
    """Tek bir rapor nesnesinin universe karşılığı (ya da neden bulunamadığı)."""

    obj: WebiObject
    report: Report
    query: Query
    confidence: str = YOK                     # KESIN | OLASI | YOK
    reason: str = ""
    universe: Optional[UniverseInfo] = None   # eşleşen universe tanımı
    uni_object: Optional[dict] = None         # business layer nesnesi
    candidates: list[dict] = field(default_factory=list)  # belirsizse adaylar
    #: Nesne raporda FİİLEN kullanılıyor mu? True/False/None.
    #: None = bilinmiyor (rapor içi katman okunamadı). "Bilinmiyor"u
    #: "kullanılmıyor" saymak yanlış ölü nesne ilanına yol açardı.
    used_in_report: Optional[bool] = None
    #: Nesneyi kullanan rapor değişkenlerinin adları
    used_by_variables: list[str] = field(default_factory=list)

    @property
    def matched(self) -> bool:
        return self.uni_object is not None

    @property
    def uni_folder(self) -> str:
        return (self.uni_object or {}).get("folder", "")

    @property
    def select(self) -> str:
        return (self.uni_object or {}).get("select", "")

    @property
    def where(self) -> str:
        return (self.uni_object or {}).get("where", "")

    def label(self) -> str:
        """`Klasör\\Nesne` — arayüzde ve indekste kullanılan okunur ad."""
        f = self.uni_folder
        return (f + "\\" if f else "") + (self.uni_object or {}).get("name", self.obj.name)


@dataclass
class Impact:
    """Bir kolonun/tablonun/universe nesnesinin etkilediği her şey.

    `partial` alanına dikkat: SQL'i çözülemeyen universe nesneleri varsa bu
    liste **eksik olabilir**. Etki analizinde eksik listeyi tam sanmak, en
    pahalı hata türüdür; bu yüzden ayrıca taşınıyor.
    """

    source: str = ""                                    # "SATIS.TUTAR" gibi
    uni_objects: list[tuple[UniverseInfo, dict]] = field(default_factory=list)
    matches: list[ObjectMatch] = field(default_factory=list)
    partial: list[str] = field(default_factory=list)    # çözülemeyen SQL uyarıları

    # ÖNEMLİ — bu üç özellik ve `variables` bir kez `if x not in liste` ile
    # ayıklama yapıyordu. İki ayrı bedeli vardı:
    #
    # 1. HIZ. Bunlar dataclass; `==` bütün alanları karşılaştırır — bir
    #    `Report` için raporun BÜTÜN sorguları ve nesneleri, bir `ObjectMatch`
    #    için ayrıca `UniverseInfo`nun bütün nesne/tablo listeleri. Word
    #    sözlüğü profilinde 8,5 saniyenin 4,2'si buradaydı: 7 milyon `__eq__`.
    # 2. DOĞRULUK. Değer eşitliği, adı ve içeriği aynı olan İKİ AYRI raporu
    #    tek sayardı. Bunlar farklı nesnelerdir ve etki listesinde ikisi de
    #    görünmelidir.
    #
    # Çözüm ikisini birden düzeltiyor: aynı nesne örneği `id()` ile ayıklanır.
    @property
    def reports(self) -> list[Report]:
        out: list[Report] = []
        görülen: set[int] = set()
        for m in self.matches:
            if id(m.report) not in görülen:
                görülen.add(id(m.report))
                out.append(m.report)
        return out

    @property
    def queries(self) -> list[tuple[Report, Query]]:
        out: list[tuple[Report, Query]] = []
        görülen: set[tuple[int, int]] = set()
        for m in self.matches:
            k = (id(m.report), id(m.query))
            if k not in görülen:
                görülen.add(k)
                out.append((m.report, m.query))
        return out

    @property
    def folders(self) -> list[str]:
        # Klasör bir metin; burada değer eşitliği DOĞRU olandır (aynı yolu
        # gösteren iki rapor tek klasör satırı üretmeli). Yalnız arama küme
        # üzerinden yapılıyor.
        out: list[str] = []
        görülen: set[str] = set()
        for r in self.reports:
            if r.folder and r.folder not in görülen:
                görülen.add(r.folder)
                out.append(r.folder)
        return out

    @property
    def variables(self) -> list[tuple[Report, str]]:
        """Etkilenen rapor değişkenleri — formülü bu nesneye dayananlar.

        Değişken üzerinden dolaylı kullanım, doğrudan kullanım kadar kırılgandır
        ve gözden kaçmaya en müsait olanıdır.
        """
        out: list[tuple[Report, str]] = []
        görülen: set[tuple[int, str]] = set()
        for m in self.matches:
            for vn in m.used_by_variables:
                k = (id(m.report), vn)
                if k not in görülen:
                    görülen.add(k)
                    out.append((m.report, vn))
        return out

    def summary(self) -> str:
        s = "%d universe nesnesi, %d sorgu, %d rapor" % (
            len(self.uni_objects), len(self.queries), len(self.reports))
        d = self.variables
        if d:
            s += ", %d değişken" % len(d)
        if self.partial:
            s += "  (⚠ %d nesnenin SQL'i çözülemedi — liste eksik olabilir)" % len(self.partial)
        return s


@dataclass
class LineageIndex:
    """Eşleşmeler + tersine indeks (where-used) + kolon/tablo indeksi.

    `matches` sırası girdi sırasını korur; arayüz bunu doğrudan tablo olarak
    gösterebilir.
    """

    matches: list[ObjectMatch] = field(default_factory=list)
    #: universe anahtarı → UniverseInfo
    universes: dict[str, UniverseInfo] = field(default_factory=dict)
    #: (universe, business layer klasörü, nesne adı) → eşleşmeler ← tersine indeks
    #: Klasör de anahtarda: aynı adlı iki nesne farklı klasörlerde olabilir ve
    #: biri kullanılırken öbürü ölü olabilir.
    by_object: dict[tuple[str, str, str], list[ObjectMatch]] = field(default_factory=dict)
    #: (universe, klasör, ad) → SELECT/WHERE çözümlemesi
    object_sql: dict[tuple[str, str, str], sqlrefs.SelectAnalysis] = field(default_factory=dict)
    #: "tablo.kolon" → o kolona dayanan universe nesneleri
    by_column: dict[str, list[tuple[UniverseInfo, dict]]] = field(default_factory=dict)
    #: "tablo" → o tabloya dayanan universe nesneleri
    by_table: dict[str, list[tuple[UniverseInfo, dict]]] = field(default_factory=dict)
    #: SQL'i çözülemeyen nesneler: "Universe ▸ Klasör\\Ad — gerekçe"
    unparsed: list[str] = field(default_factory=list)
    #: `columns_of` klasörsüz çağrıldığında kullanılan ikincil indeks.
    #: Tembel kurulur; indeks kurulduktan sonra `object_sql` değişmez.
    _by_uni_obj: Optional[dict] = field(default=None, repr=False, compare=False)

    # ------------------------------------------------------------ istatistik
    @property
    def unmatched(self) -> list[ObjectMatch]:
        return [m for m in self.matches if not m.matched]

    @property
    def stats(self) -> dict:
        toplam = len(self.matches)
        kesin = sum(1 for m in self.matches if m.confidence == KESIN)
        olasi = sum(1 for m in self.matches if m.confidence == OLASI)
        yok = toplam - kesin - olasi
        return {
            "toplam": toplam,
            "kesin": kesin,
            "olası": olasi,
            "yok": yok,
            "oran": (kesin + olasi) / toplam if toplam else 0.0,
        }

    # ------------------------------------------------------- sorgu yüzeyi
    def where_used(self, universe: str, object_name: str,
                   folder: Optional[str] = None) -> list[ObjectMatch]:
        """Bir universe nesnesi hangi rapor/sorgularda kullanılıyor?

        `folder` verilirse yalnız o business layer klasöründeki nesne; verilmezse
        o adı taşıyan bütün klasörlerin kullanımları birleştirilir.
        """
        uk, ad = universe_key(universe), fold(object_name)
        if folder is not None:
            return list(self.by_object.get((uk, fold(folder), ad), []))
        out: list[ObjectMatch] = []
        for (u, _f, n), lst in self.by_object.items():
            if u == uk and n == ad:
                out.extend(lst)
        return out

    def reports_using(self, universe: str, object_name: str,
                      folder: Optional[str] = None) -> list[Report]:
        """`where_used` sonucundaki farklı raporlar (girdi sırasını korur)."""
        out: list[Report] = []
        görülen: set[int] = set()
        for m in self.where_used(universe, object_name, folder):
            if id(m.report) not in görülen:
                görülen.add(id(m.report))
                out.append(m.report)
        return out

    def unused_objects(self) -> list[tuple[UniverseInfo, dict]]:
        """Hiçbir raporda kullanılmayan universe nesneleri (ölü nesne adayları).

        Yalnız içeriği okunmuş universe'ler için anlamlıdır; içerik okunmamışsa
        o universe atlanır (yoksa her nesne 'kullanılmıyor' görünürdü).
        """
        out: list[tuple[UniverseInfo, dict]] = []
        for uk, uni in self.universes.items():
            if not uni.objects:
                continue
            for uo in uni.objects:
                anahtar = (uk, fold(uo.get("folder", "")), fold(uo.get("name", "")))
                if not self.by_object.get(anahtar):
                    out.append((uni, uo))
        return out

    def unused_in_report(self) -> list[ObjectMatch]:
        """Sorguda çekilip raporda hiç kullanılmayan nesneler.

        Sorguyu gereksiz yere ağırlaştıran nesnelerdir; BI ekiplerinin ilk
        temizlik kalemi. `used_in_report is None` olanlar (rapor içi katmanı
        okunamayan raporlar) **dışarıda bırakılır** — bilinmiyorsa suçlamayız.
        """
        return [m for m in self.matches if m.used_in_report is False]

    def ungoverned_queries(self) -> list[tuple[Report, object, int]]:
        """Universe kullanmayan sorgular: (rapor, sorgu, nesne sayısı).

        Serbest SQL (free-hand SQL), Excel ya da başka bir sağlayıcıya
        dayanan sorgulardır. Kendi başına bir yönetişim bulgusudur:

        * anlam katmanını atladıkları için **hiçbir lineage aracı izini
          süremez** — bu araç dahil;
        * veri tabanı değişince sessizce kırılırlar, etki analizinde
          görünmezler;
        * içlerindeki iş kuralı universe'te değil rapor içinde saklıdır,
          yani ekipte tek kişinin bilgisinde kalır.

        Bunu "universe bulunamadı" diye raporlamak yanlış işe yönlendirirdi:
        aranacak kayıp bir universe yok.
        """
        out: list[tuple[Report, object, int]] = []
        görülen: set[tuple[int, int]] = set()
        sayac: dict[tuple[int, int], int] = {}
        for m in self.matches:
            if m.reason != R_UNIVERSE_KULLANMIYOR:
                continue
            k = (id(m.report), id(m.query))
            sayac[k] = sayac.get(k, 0) + 1
            if k not in görülen:
                görülen.add(k)
                out.append((m.report, m.query, 0))
        return [(r, q, sayac[(id(r), id(q))]) for r, q, _ in out]

    def report_variables(self) -> list[tuple[Report, object]]:
        """Bütün raporlardaki değişkenler (rapor, ReportVariable)."""
        out: list[tuple[Report, object]] = []
        görülen: set[int] = set()
        for m in self.matches:
            if id(m.report) in görülen:
                continue
            görülen.add(id(m.report))
            for v in m.report.variables or ():
                out.append((m.report, v))
        return out

    def explain(self, m: ObjectMatch) -> list[tuple[str, str]]:
        """Bir eşleşmenin **kanıt zinciri**: (başlık, değer) çiftleri.

        Etki analizine güvenilmesi için sonucun doğru olması yetmez; *neden*
        öyle olduğunun gösterilebilmesi gerekir. Bu liste "identifier mi tuttu
        yoksa ad mı, hangi SQL'den hangi kolon çıktı, başka aday var mıydı"
        sorularını tek yerde cevaplar.
        """
        out: list[tuple[str, str]] = [
            ("Rapor", "%s%s" % (m.report.name,
                                ("  ▸ " + m.report.folder) if m.report.folder else "")),
            ("Sorgu", "%s%s" % (m.query.name,
                                ("  ▸ " + m.query.universe) if m.query.universe else "")),
            ("Rapor nesnesi", m.obj.name),
            ("  niteliği", m.obj.qualification or "—"),
            ("  identifier", m.obj.identifier or "(yok)"),
            ("Eşleşme", "%s — %s" % (m.confidence.upper(), m.reason)),
        ]

        if m.confidence == KESIN and m.reason == R_IDENTIFIER:
            out.append(("  nasıl", "Rapor ile universe aynı teknik kimliği taşıyor; "
                                   "ad değişse bile bu eşleşme doğrudur."))
        elif m.reason == R_AD:
            out.append(("  nasıl", "Adlar Türkçeye duyarlı kıvırmayla birebir aynı "
                                   "ve universe'te bu adda tek nesne var."))
        elif m.reason == R_AD_GEVSEK:
            out.append(("  nasıl", "Adlar ancak imler düşürülünce eşleşti "
                                   "(ör. ı/i, ş/s). Bu yüzden OLASI sayıldı."))
        elif m.reason == R_AD_COK:
            out.append(("  nasıl", "Universe'te bu adda birden çok nesne var; "
                                   "hangisi olduğu KESİN DEĞİL."))

        if m.candidates:
            out.append(("  adaylar", " · ".join(
                "%s%s" % ((c.get("folder", "") + "\\") if c.get("folder") else "",
                          c.get("name", "")) for c in m.candidates)))

        if m.universe is None:
            out.append(("Universe", "bulunamadı — %s" % m.reason))
            return out
        out.append(("Universe", m.universe.name))
        if not m.matched:
            out.append(("Universe nesnesi", "eşleşmedi — %s" % m.reason))
            return out

        uo = m.uni_object or {}
        out.append(("Universe nesnesi", m.label()))
        out.append(("  identifier", uo.get("identifier", "") or "(yok)"))
        if uo.get("description"):
            out.append(("  açıklama", uo["description"]))

        ham = (uo.get("select") or "").strip()
        out.append(("SELECT", ham or "(boş)"))
        an = self.object_sql.get(
            (universe_key(m.universe.name), fold(uo.get("folder", "")),
             fold(uo.get("name", ""))))
        if an is not None:
            cozulmus = " ".join((an.resolved or "").split())
            if cozulmus and cozulmus != " ".join(ham.split()):
                out.append(("  çözülmüş", cozulmus))
            if an.functions:
                out.append(("  @-fonksiyonları", ", ".join(an.functions)))
            out.append(("Dayandığı kolonlar",
                        ", ".join(str(r) for r in an.refs) or "(çıkarılamadı)"))
            if an.unresolved:
                out.append(("  ⚠ çözülemeyen", "; ".join(an.unresolved)))

        out.append(("Raporda kullanılıyor",
                    {True: "evet", False: "HAYIR — sorguda çekiliyor ama "
                                          "bloklarda/değişkenlerde geçmiyor",
                     None: "bilinmiyor (rapor içi katman okunamadı)"}[m.used_in_report]))
        if m.used_by_variables:
            out.append(("  kullanan değişkenler", ", ".join(m.used_by_variables)))
        return out

    # ----------------------------------------------------------- etki analizi
    def _impact(self, kaynak: str,
                hedefler: list[tuple[UniverseInfo, dict]]) -> Impact:
        """Universe nesneleri listesinden rapor kullanımlarına iner."""
        imp = Impact(source=kaynak, uni_objects=list(hedefler), partial=list(self.unparsed))
        # `if m not in imp.matches` idi. `ObjectMatch` dataclass olduğundan `==`
        # bağlı `UniverseInfo`nun bütün nesne ve tablo listelerini karşılaştırıyor;
        # aynı eşleşme birden çok universe nesnesinden gelebildiği için liste
        # büyüdükçe maliyet kareleniyordu. Aynı örnek `id()` ile ayıklanır.
        görülen: set[int] = set()
        for uni, uo in hedefler:
            uk = universe_key(uni.name)
            anahtar = (uk, fold(uo.get("folder", "")), fold(uo.get("name", "")))
            for m in self.by_object.get(anahtar, ()):
                if id(m) not in görülen:
                    görülen.add(id(m))
                    imp.matches.append(m)
        return imp

    def impact_of_column(self, table: str, column: str) -> Impact:
        """«Bu kolonu kaldırsam ne kırılır?» — kolondan raporlara."""
        anahtar = column_key(table, column)
        return self._impact("%s.%s" % (table, column), self.by_column.get(anahtar, []))

    def impact_of_table(self, table: str) -> Impact:
        """«Bu tabloyu kaldırsam ne kırılır?»"""
        return self._impact(table, self.by_table.get(fold(table), []))

    def impact_of_object(self, universe: str, object_name: str,
                         folder: Optional[str] = None) -> Impact:
        """Bir universe nesnesinin etkisi (doğrudan tersine indeksten)."""
        uk = universe_key(universe)
        uni = self.universes.get(uk)
        hedefler: list[tuple[UniverseInfo, dict]] = []
        if uni is not None:
            for uo in uni.objects or ():
                if fold(uo.get("name", "")) != fold(object_name):
                    continue
                if folder is not None and fold(uo.get("folder", "")) != fold(folder):
                    continue
                hedefler.append((uni, uo))
        return self._impact(object_name, hedefler)

    def columns_of(self, universe: str, object_name: str,
                   folder: Optional[str] = None) -> list[sqlrefs.ColumnRef]:
        """Bir universe nesnesinin dayandığı `tablo.kolon` göndermeleri.

        ÖNEMLİ — burası bir kez `object_sql`'i baştan sona TARIYORDU. Excel
        raporu bu yöntemi her eşleşme için bir kez çağırdığından maliyet
        eşleşme × nesne oluyordu: 800 rapor / 30 universe ölçeğinde
        38 400 × 24 000 ≈ 921 milyon döngü, tek başına 206 saniye. Oysa
        `object_sql` zaten `(universe, klasör, ad)` ile anahtarlı — klasör
        biliniyorsa doğrudan bakılır. (Aynı sınıf hata `sqlrefs.object_maps`
        içinde de yaşandı; orada da harita her çağrıda yeniden kuruluyordu.)
        """
        uk = universe_key(universe)
        if folder is not None:
            an = self.object_sql.get((uk, fold(folder), fold(object_name)))
            return list(an.refs) if an is not None else []
        # Klasör verilmediyse: (universe, ad) → refs ikincil indeksi, tembel kurulur
        if self._by_uni_obj is None:
            ikincil: dict[tuple[str, str], list[sqlrefs.ColumnRef]] = {}
            for (u, _f, n), an in self.object_sql.items():
                ikincil.setdefault((u, n), list(an.refs))
            self._by_uni_obj = ikincil
        return list(self._by_uni_obj.get((uk, fold(object_name)), ()))

    def orphan_columns(self) -> list[tuple[UniverseInfo, dict, sqlrefs.ColumnRef]]:
        """SQL'de geçen ama data foundation'da bulunmayan kolonlar.

        Universe ile veritabanı şemasının ayrıştığı yerleri gösterir: nesne
        SQL'i var olmayan bir kolona dayanıyorsa sorgu çalışma anında patlar.
        """
        out: list[tuple[UniverseInfo, dict, sqlrefs.ColumnRef]] = []
        for uk, uni in self.universes.items():
            if not uni.table_infos:
                continue          # şema okunmamış — "yok" diyemeyiz
            bilinen = set()
            for ti in uni.table_infos:
                t = fold(ti.get("name", ""))
                for c in ti.get("columns") or ():
                    bilinen.add("%s.%s" % (t, fold(c.get("name", ""))))
            # Nesne aramasını sözlüğe çeviriyoruz: liste üzerinde `next(...)`
            # her kayıt için baştan taradığı için maliyet nesne sayısının
            # karesi oluyordu (aynı tuzak sqlrefs.object_maps'te de vardı).
            nesne_ara = {(fold(o.get("folder", "")), fold(o.get("name", ""))): o
                         for o in uni.objects or ()}
            for (u, f, n), an in self.object_sql.items():
                if u != uk:
                    continue
                uo = nesne_ara.get((f, n))
                if uo is None:
                    continue
                for r in an.refs:
                    if r.key not in bilinen:
                        out.append((uni, uo, r))
        return out


# -------------------------------------------------------------- eşleştirme
def _universe_map(defs: Iterable[UniverseInfo]) -> dict[str, UniverseInfo]:
    """Universe tanımlarını anahtarlarına göre indeksler.

    Aynı ada sahip birden çok universe olursa **içeriği okunmuş olan** yeğlenir;
    eşitlikte ilki kalır (girdi sırası kararlıdır).
    """
    out: dict[str, UniverseInfo] = {}
    for u in defs or ():
        k = universe_key(u.name)
        if not k:
            continue
        mevcut = out.get(k)
        if mevcut is None or (not mevcut.objects and u.objects):
            out[k] = u
    return out


def _object_index(uni: UniverseInfo) -> tuple[dict, dict, dict]:
    """Universe nesnelerini identifier / kesin ad / gevşek ad anahtarlarıyla indeksler."""
    by_id: dict[str, dict] = {}
    by_name: dict[str, list[dict]] = {}
    by_loose: dict[str, list[dict]] = {}
    for uo in uni.objects or ():
        ident = (uo.get("identifier") or "").strip()
        if ident:
            by_id.setdefault(ident, uo)
        ad = uo.get("name") or ""
        if ad:
            by_name.setdefault(fold(ad), []).append(uo)
            by_loose.setdefault(loose(ad), []).append(uo)
    return by_id, by_name, by_loose


def _match_one(obj: WebiObject, uni: Optional[UniverseInfo],
               idx: Optional[tuple[dict, dict, dict]],
               universe_adi: str = "") -> tuple[str, str, Optional[dict], list[dict]]:
    """(kesinlik, gerekçe, universe_nesnesi, adaylar) döndürür.

    `universe_adi` sorgunun bildirdiği universe adıdır. Boşsa sorgu bir
    universe'e hiç bağlı değildir; bu "bulunamadı" değil, "kullanmıyor"dur.
    """
    if uni is None:
        return (YOK, R_UNIVERSE_YOK if universe_adi.strip()
                else R_UNIVERSE_KULLANMIYOR, None, [])
    if not uni.objects:
        return YOK, R_ICERIK_YOK, None, []

    by_id, by_name, by_loose = idx or _object_index(uni)

    # 1) identifier birebir — en güvenilir kaynak
    ident = (obj.identifier or "").strip()
    if ident and ident in by_id:
        return KESIN, R_IDENTIFIER, by_id[ident], []

    # 2) ad birebir (Türkçeye duyarlı kıvırma)
    aday = by_name.get(fold(obj.name)) or []
    if len(aday) == 1:
        return KESIN, R_AD, aday[0], []
    if len(aday) > 1:
        # Aynı adda birden çok nesne: hangisi olduğu belirsiz — uydurma.
        return OLASI, R_AD_COK, aday[0], list(aday)

    # 3) gevşek ad (imler düşürülmüş) — yalnız 'olası'
    aday = by_loose.get(loose(obj.name)) or []
    if len(aday) == 1:
        return OLASI, R_AD_GEVSEK, aday[0], []
    if len(aday) > 1:
        return OLASI, R_AD_COK, aday[0], list(aday)

    return YOK, R_BULUNAMADI, None, []


def build_index(result: AnalysisResult) -> LineageIndex:
    """Analiz sonucundan lineage indeksini kurar.

    Her rapor nesnesi için ya bir universe nesnesi ya da eşleşmeme gerekçesi
    üretir; ayrıca tersine indeksi (universe nesnesi → kullanan raporlar)
    doldurur.
    """
    unis = _universe_map(result.universe_defs)
    # Universe başına nesne indeksi bir kez kurulur (rapor sayısıyla çarpılmasın)
    idx_cache: dict[str, tuple[dict, dict, dict]] = {}

    index = LineageIndex(universes=unis)
    for rapor in result.reports or ():
        # Rapor içi katman (parser/reportspec): hangi nesne bloklarda ya da
        # değişkenlerde FİİLEN kullanılıyor? Okunamadıysa küme boş kalır ve
        # "kullanılmıyor" DEMEYİZ — bilinmiyor deriz.
        kullanilan = {fold(a) for a in (rapor.used_objects or ())}
        katman_var = bool(rapor.used_objects) or bool(rapor.variables)
        degisken_ref: dict[str, list[str]] = {}
        for v in rapor.variables or ():
            for ad in getattr(v, "refs", ()) or ():
                degisken_ref.setdefault(fold(ad), []).append(v.name)

        for sorgu in rapor.queries or ():
            uni_adi = sorgu.universe_file or sorgu.universe or ""
            uk = universe_key(uni_adi)
            uni = unis.get(uk)
            if uni is not None and uk not in idx_cache:
                idx_cache[uk] = _object_index(uni)
            for obj in sorgu.objects or ():
                kesinlik, gerekce, uo, adaylar = _match_one(
                    obj, uni, idx_cache.get(uk), uni_adi)
                m = ObjectMatch(obj=obj, report=rapor, query=sorgu,
                                confidence=kesinlik, reason=gerekce,
                                universe=uni, uni_object=uo, candidates=adaylar)
                if katman_var:
                    m.used_in_report = fold(obj.name) in kullanilan
                m.used_by_variables = degisken_ref.get(fold(obj.name), [])
                index.matches.append(m)
                # Tersine indekse yazılırken BELİRSİZ eşleşme bütün adaylara
                # işlenir. Sebep: tek adayı seçip öbürünü "hiç kullanılmıyor"
                # göstermek, silinmemesi gereken bir nesneyi ölü ilan etmek
                # demektir. Kullanımdan emin değilsek ölü de diyemeyiz.
                for hedef in (m.candidates or ([uo] if uo is not None else [])):
                    anahtar = (uk, fold(hedef.get("folder", "")),
                               fold(hedef.get("name", "")))
                    index.by_object.setdefault(anahtar, []).append(m)

    _build_sql_index(index)
    return index


def _build_sql_index(index: LineageIndex) -> None:
    """Universe nesnelerinin SELECT/WHERE'ini çözüp kolon/tablo indeksini kurar.

    Bu adım zincirin **veritabanı ucunu** bağlar: `tablo.kolon → universe
    nesnesi`. Rapor ucu `by_object` ile zaten bağlıydı; ikisi birleşince
    "bu kolonu kaldırsam hangi rapor kırılır?" cevaplanabilir hâle gelir.
    """
    for uk, uni in index.universes.items():
        nesneler = uni.objects or []
        if not nesneler:
            continue
        # `@Select` hedef haritası universe başına BİR KEZ kurulur. Her nesne
        # için yeniden kurmak maliyeti nesne sayısının KARESİ yapıyordu:
        # 3 200 nesnede indeks kurma 6,6 sn, 36 000 nesnede pratikte bitmiyordu.
        haritalar = sqlrefs.object_maps(nesneler)
        for uo in nesneler:
            ad, klasor = uo.get("name") or "", uo.get("folder") or ""
            if not ad:
                continue
            ifade = (uo.get("select") or "")
            kosul = (uo.get("where") or "")
            an = sqlrefs.analyze(
                (ifade + ("\n" + kosul if kosul else "")), nesneler, haritalar)
            # SDK'nın kendi mapping/lineage çıktısıyla çapraz doğrula (madde B):
            # ayrıştırıcının göremediği göndermeler varsa onları da indeksle.
            for ek in sqlrefs.cross_check(an, uo.get("mapping", ""), uo.get("lineage", "")):
                t, _, c = ek.partition(".")
                if t and c:
                    an.refs.append(sqlrefs.ColumnRef(table=t, column=c))

            anahtar = (uk, fold(klasor), fold(ad))
            index.object_sql[anahtar] = an
            if an.unresolved:
                index.unparsed.append("%s ▸ %s%s — %s" % (
                    uni.name, (klasor + "\\") if klasor else "", ad,
                    "; ".join(an.unresolved)))

            gorulen_tablo = set()
            for r in an.refs:
                index.by_column.setdefault(r.key, []).append((uni, uo))
                tf = fold(r.table)
                if tf not in gorulen_tablo:
                    gorulen_tablo.add(tf)
                    index.by_table.setdefault(tf, []).append((uni, uo))
