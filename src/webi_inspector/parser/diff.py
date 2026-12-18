"""İki analiz arasındaki fark — «değişiklikten önce / sonra».

Yol haritası madde 6. Etki analizinin en sık kullanımı bir *değişiklik
önerisini* değerlendirmektir: DEV'deki universe ile PROD'dakini, ya da
dünkü `.wiproj` ile bugünkünü karşılaştırıp **hangi raporun etkilendiğini**
görmek.

Fark yalnız "ne değişti"yi değil, **kimi ilgilendirdiğini** de söyler:
her değişikliğin yanında o nesneyi kullanan raporlar durur. Bu bilgi
`lineage` indeksinden gelir — silinen bir nesne için ESKİ indekse bakılır,
çünkü kullanımı bilen odur.

Karşılaştırılanlar: universe nesneleri (SQL'i dahil), data foundation
tabloları, kolonları ve join'ler.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from . import lineage as L
from .models import AnalysisResult, UniverseInfo
from .textnorm import fold, universe_key

EKLENDI, SILINDI, DEGISTI = "eklendi", "silindi", "değişti"

# Ne değişti
T_UNIVERSE, T_NESNE, T_TABLO, T_KOLON, T_JOIN = (
    "universe", "nesne", "tablo", "kolon", "join")


@dataclass
class Change:
    """Tek bir değişiklik ve kimi etkilediği."""

    kind: str                       # T_* sabitleri
    action: str                     # EKLENDI | SILINDI | DEGISTI
    universe: str
    target: str
    detail: str = ""
    #: Bu nesneyi ESKİ durumda kullanan raporlar (silinme/değişme riski)
    affected: list[str] = field(default_factory=list)

    @property
    def risky(self) -> bool:
        """Var olan bir raporu kırabilecek değişiklik mi?"""
        return self.action in (SILINDI, DEGISTI) and bool(self.affected)


@dataclass
class DiffReport:
    changes: list[Change] = field(default_factory=list)
    #: İki tarafta da içeriği okunmuş olduğu için karşılaştırılabilen universe'ler
    compared: list[str] = field(default_factory=list)
    #: Bir tarafta içeriği okunmadığı için karşılaştırılamayanlar
    skipped: list[str] = field(default_factory=list)
    #: Karşılaştırılan birimin adı — universe farkında "universe", model
    #: farkında "tablo". Özeti doğru cümleyle yazdırmak için.
    unit: str = "universe"
    #: Etkilenen raporlar ölçülebildi mi? Universe içeriği okunmamışsa
    #: `affected` listeleri boş kalır ve bu "hiçbir rapor etkilenmiyor"
    #: DEĞİL, "ölçemedik" demektir.
    impact_measurable: bool = True

    def risky(self) -> list[Change]:
        return [c for c in self.changes if c.risky]

    def by_action(self, action: str) -> list[Change]:
        return [c for c in self.changes if c.action == action]

    def summary(self) -> str:
        s = "%d %s karşılaştırıldı · %d eklendi · %d silindi · %d değişti" % (
            len(self.compared), self.unit, len(self.by_action(EKLENDI)),
            len(self.by_action(SILINDI)), len(self.by_action(DEGISTI)))
        r = self.risky()
        if r:
            s += "  ⚠ %d değişiklik var olan raporları etkiliyor" % len(r)
        elif not self.impact_measurable and self.changes:
            # "Riskli değişiklik yok" ile "riski ölçemedik" aynı şey değil.
            s += "  ⚠ etki ÖLÇÜLEMEDİ — universe içeriği okunmamış"
        if self.skipped:
            s += "  (%d universe karşılaştırılamadı — içeriği okunmamış)" % len(self.skipped)
        return s


def _uni_map(res: AnalysisResult) -> dict[str, UniverseInfo]:
    return {universe_key(u.name): u for u in (res.universe_defs or ()) if u.name}


def _obj_map(uni: UniverseInfo) -> dict[tuple[str, str], dict]:
    return {(fold(o.get("folder", "")), fold(o.get("name", ""))): o
            for o in (uni.objects or ()) if o.get("name")}


def _norm_sql(s: str) -> str:
    return " ".join((s or "").split()).lower()


def _col_map(uni: UniverseInfo) -> dict[str, set]:
    out: dict[str, set] = {}
    for ti in uni.table_infos or ():
        ad = fold(ti.get("name", ""))
        if ad:
            out[ad] = {fold(c.get("name", "")) for c in (ti.get("columns") or ())}
    return out


def _join_map(uni: UniverseInfo) -> dict[str, tuple[str, str]]:
    """karşılaştırma anahtarı → (gösterilecek etiket, kardinalite).

    Anahtar kıvrılmış hâldir (büyük/küçük harf farkı fark sayılmasın), ama
    ekranda tabloların ÖZGÜN yazımı görünmeli.
    """
    out: dict[str, tuple[str, str]] = {}
    for j in uni.joins or ():
        etiket = "%s ↔ %s" % (j.get("left", "?"), j.get("right", "?"))
        out[fold(etiket)] = (etiket, j.get("cardinality", "") or "(tanımsız)")
    return out


def compare(old: AnalysisResult, new: AnalysisResult) -> DiffReport:
    """`old` → `new` farkını, etkilenen raporlarla birlikte üretir."""
    rapor = DiffReport()
    eski_idx = L.build_index(old)          # kullanım bilgisi ESKİ durumdan gelir
    rapor.impact_measurable = bool(eski_idx.by_column or eski_idx.matches)
    eski_unis, yeni_unis = _uni_map(old), _uni_map(new)

    for uk in sorted(set(eski_unis) | set(yeni_unis)):
        e, y = eski_unis.get(uk), yeni_unis.get(uk)
        ad = (y or e).name

        if e is None:
            rapor.changes.append(Change(T_UNIVERSE, EKLENDI, ad, ad,
                                        "Universe yeni eklendi"))
            continue
        if y is None:
            kullananlar = [r.name for r in _reports_of(eski_idx, uk)]
            rapor.changes.append(Change(T_UNIVERSE, SILINDI, ad, ad,
                                        "Universe kaldırıldı", kullananlar))
            continue
        if not (e.objects or e.table_infos) or not (y.objects or y.table_infos):
            rapor.skipped.append(ad)
            continue
        rapor.compared.append(ad)
        _compare_universe(ad, uk, e, y, eski_idx, rapor.changes)

    # Riskli olanlar başa
    rapor.changes.sort(key=lambda c: (not c.risky, c.universe, c.kind, c.target))
    return rapor


def _reports_of(index: L.LineageIndex, uk: str) -> list:
    # Ayıklama `id()` ile: `Report` dataclass olduğundan `==` raporun bütün
    # sorgu ve nesne listelerini karşılaştırır (yavaş), üstelik adı ve içeriği
    # aynı olan İKİ AYRI raporu tek sayar (yanlış). Bkz. `lineage.Impact`.
    out = []
    görülen: set[int] = set()
    for m in index.matches:
        if m.universe is not None and universe_key(m.universe.name) == uk:
            if id(m.report) not in görülen:
                görülen.add(id(m.report))
                out.append(m.report)
    return out


def _compare_universe(ad: str, uk: str, e: UniverseInfo, y: UniverseInfo,
                      eski_idx: L.LineageIndex, out: list[Change]) -> None:
    # --- Nesneler ---
    eo, yo = _obj_map(e), _obj_map(y)
    for anahtar in sorted(set(eo) | set(yo)):
        klasor, nesne = anahtar
        eski, yeni = eo.get(anahtar), yo.get(anahtar)
        etiket = "%s%s" % ((eski or yeni).get("folder", "") + "\\"
                           if (eski or yeni).get("folder") else "",
                           (eski or yeni).get("name", ""))
        if eski is None:
            out.append(Change(T_NESNE, EKLENDI, ad, etiket, "Yeni nesne"))
            continue

        kullananlar = [m.report.name for m in
                       eski_idx.where_used(ad, eski.get("name", ""),
                                           eski.get("folder", ""))]
        kullananlar = sorted(set(kullananlar))
        if yeni is None:
            out.append(Change(T_NESNE, SILINDI, ad, etiket,
                              "Nesne kaldırıldı", kullananlar))
            continue
        if _norm_sql(eski.get("select")) != _norm_sql(yeni.get("select")):
            out.append(Change(
                T_NESNE, DEGISTI, ad, etiket,
                "SELECT değişti: %s  →  %s" % (
                    (eski.get("select") or "")[:60], (yeni.get("select") or "")[:60]),
                kullananlar))
        elif _norm_sql(eski.get("where")) != _norm_sql(yeni.get("where")):
            out.append(Change(T_NESNE, DEGISTI, ad, etiket,
                              "WHERE değişti", kullananlar))

    # --- Tablolar ve kolonlar ---
    ec, yc = _col_map(e), _col_map(y)
    for tablo in sorted(set(ec) | set(yc)):
        if tablo not in ec:
            out.append(Change(T_TABLO, EKLENDI, ad, tablo.upper(), "Yeni tablo"))
            continue
        if tablo not in yc:
            out.append(Change(T_TABLO, SILINDI, ad, tablo.upper(), "Tablo kaldırıldı",
                              _column_users(eski_idx, tablo)))
            continue
        for kolon in sorted(ec[tablo] - yc[tablo]):
            out.append(Change(
                T_KOLON, SILINDI, ad, "%s.%s" % (tablo.upper(), kolon.upper()),
                "Kolon kaldırıldı",
                _column_users(eski_idx, tablo, kolon)))
        for kolon in sorted(yc[tablo] - ec[tablo]):
            out.append(Change(T_KOLON, EKLENDI, ad,
                              "%s.%s" % (tablo.upper(), kolon.upper()), "Yeni kolon"))

    # --- Join'ler ---
    ej, yj = _join_map(e), _join_map(y)
    for anahtar in sorted(set(ej) | set(yj)):
        etiket = (yj.get(anahtar) or ej.get(anahtar))[0]
        if anahtar not in ej:
            out.append(Change(T_JOIN, EKLENDI, ad, etiket, "Yeni join: " + yj[anahtar][1]))
        elif anahtar not in yj:
            out.append(Change(T_JOIN, SILINDI, ad, etiket, "Join kaldırıldı"))
        elif ej[anahtar][1] != yj[anahtar][1]:
            out.append(Change(T_JOIN, DEGISTI, ad, etiket,
                              "Kardinalite: %s → %s" % (ej[anahtar][1], yj[anahtar][1])))


def _column_users(index: L.LineageIndex, table: str,
                  column: Optional[str] = None) -> list[str]:
    """Bu kolonu/tabloyu kullanan raporlar (eski indeksten)."""
    imp = (index.impact_of_column(table, column) if column
           else index.impact_of_table(table))
    return sorted({r.name for r in imp.reports})


# ---------------------------------------------------------------------------
# İki PowerDesigner model SÜRÜMÜ arasındaki fark
# ---------------------------------------------------------------------------
# Universe farkı "BI tarafında ne değişti" der. Model farkı ondan öncesini
# söyler: **veri tabanı tarafında ne değişecek** ve o değişiklik hangi rapora
# çarpacak. Tasarımcı kolonu daha kaldırmadan cevabı görebilsin diye.
T_MODEL_TABLO, T_MODEL_KOLON, T_MODEL_FK = (
    "model tablosu", "model kolonu", "model ilişkisi")


def _model_tables(m) -> dict[str, object]:
    return {fold(t.name): t for t in (m.tables or ()) if t.name}


def _model_cols(t) -> dict[str, object]:
    return {fold(c.name): c for c in (t.columns or ()) if c.name}


def _fk_key(r) -> str:
    """Yön dahil ilişki anahtarı. Kolon çiftleri de anahtarın parçası —
    aynı iki tablo arasında birden çok ilişki olabilir (ör. hem gönderen
    hem alıcı aynı MUSTERI tablosuna bakar)."""
    ciftler = ",".join(sorted("%s>%s" % (fold(a), fold(b)) for a, b in (r.joins or ())))
    return "%s|%s|%s" % (fold(r.parent_table), fold(r.child_table), ciftler)


def _fk_label(r) -> str:
    ciftler = ", ".join("%s→%s" % (a, b) for a, b in (r.joins or ()))
    return "%s → %s%s" % (r.parent_table or "?", r.child_table or "?",
                          "  (%s)" % ciftler if ciftler else "")


def compare_models(old, new, index: Optional[L.LineageIndex] = None) -> DiffReport:
    """`old` → `new` model farkı; her değişiklik hangi raporu ilgilendiriyor.

    `index` verilirse etkilenen raporlar lineage'dan doldurulur. Verilmezse
    (ya da universe içeriği okunmamışsa) `affected` boş kalır — bu
    "hiçbir rapor etkilenmiyor" demek DEĞİLDİR, `DiffReport.impact_measurable`
    bunu ayırır.
    """
    rapor = DiffReport(unit="tablo")
    # Kolon düzeyi etki ancak universe içeriği okunmuşsa ölçülebilir.
    rapor.impact_measurable = bool(index is not None and index.by_column)

    et, yt = _model_tables(old), _model_tables(new)
    for tk in sorted(set(et) | set(yt)):
        e, y = et.get(tk), yt.get(tk)
        ad = (y or e).name

        if e is None:
            rapor.changes.append(Change(T_MODEL_TABLO, EKLENDI, ad, ad,
                                        "Modele yeni tablo eklendi"))
            continue
        if y is None:
            rapor.changes.append(Change(
                T_MODEL_TABLO, SILINDI, ad, ad, "Tablo modelden kaldırıldı",
                _model_users(index, e.name)))
            continue

        rapor.compared.append(ad)
        _compare_table(ad, e, y, index, rapor.changes)

    _compare_fks(old, new, index, rapor.changes)

    rapor.changes.sort(key=lambda c: (not c.risky, c.universe, c.kind, c.target))
    return rapor


def _compare_table(ad: str, e, y, index, out: list[Change]) -> None:
    ec, yc = _model_cols(e), _model_cols(y)
    for ck in sorted(set(ec) | set(yc)):
        ek, yk = ec.get(ck), yc.get(ck)
        kolon_ad = (yk or ek).name
        etiket = "%s.%s" % (ad, kolon_ad)

        if ek is None:
            out.append(Change(T_MODEL_KOLON, EKLENDI, ad, etiket, "Yeni kolon"))
            continue
        kullananlar = _model_users(index, ad, ek.name)
        if yk is None:
            out.append(Change(T_MODEL_KOLON, SILINDI, ad, etiket,
                              "Kolon modelden kaldırıldı", kullananlar))
            continue

        # Tip değişikliği: VARCHAR(10) → VARCHAR(5) sessizce kırpar,
        # NUMERIC → VARCHAR raporun toplamını bozar.
        e_tip = _tip(ek)
        y_tip = _tip(yk)
        if e_tip != y_tip:
            out.append(Change(T_MODEL_KOLON, DEGISTI, ad, etiket,
                              "Tip: %s → %s" % (e_tip or "?", y_tip or "?"),
                              kullananlar))
        # NOT NULL sonradan konursa mevcut boş satırlar yüzünden yükleme patlar
        if ek.mandatory != yk.mandatory:
            out.append(Change(
                T_MODEL_KOLON, DEGISTI, ad, etiket,
                "Zorunluluk: %s → %s" % ("NOT NULL" if ek.mandatory else "NULL",
                                         "NOT NULL" if yk.mandatory else "NULL"),
                kullananlar))
        if ek.primary_key != yk.primary_key:
            out.append(Change(
                T_MODEL_KOLON, DEGISTI, ad, etiket,
                "Birincil anahtar: %s → %s" % ("evet" if ek.primary_key else "hayır",
                                               "evet" if yk.primary_key else "hayır"),
                kullananlar))


def _tip(c) -> str:
    t = (c.data_type or "").strip()
    u = (c.length or "").strip()
    return "%s(%s)" % (t, u) if u and "(" not in t else t


def _compare_fks(old, new, index, out: list[Change]) -> None:
    ef = {_fk_key(r): r for r in (old.references or ())}
    yf = {_fk_key(r): r for r in (new.references or ())}
    for k in sorted(set(ef) | set(yf)):
        e, y = ef.get(k), yf.get(k)
        r = y or e
        kapsam = r.parent_table or r.child_table or ""
        if e is None:
            out.append(Change(T_MODEL_FK, EKLENDI, kapsam, _fk_label(r),
                              "Yeni ilişki: " + (r.cardinality or "(tanımsız)")))
        elif y is None:
            out.append(Change(T_MODEL_FK, SILINDI, kapsam, _fk_label(r),
                              "İlişki kaldırıldı — universe join'i dayanaksız kalır",
                              _model_users(index, r.child_table)))
        elif (e.cardinality or "") != (y.cardinality or ""):
            # Kardinalite değişimi en sinsi olanı: sorgu çalışır, sayı yanlış çıkar.
            out.append(Change(
                T_MODEL_FK, DEGISTI, kapsam, _fk_label(r),
                "Kardinalite: %s → %s" % (e.cardinality or "(tanımsız)",
                                          y.cardinality or "(tanımsız)"),
                _model_users(index, r.child_table)))


def _model_users(index: Optional[L.LineageIndex], table: str,
                 column: Optional[str] = None) -> list[str]:
    if index is None:
        return []
    imp = (index.impact_of_column(table, column) if column
           else index.impact_of_table(table))
    return sorted({r.name for r in imp.reports})
