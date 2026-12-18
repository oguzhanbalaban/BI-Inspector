"""PowerDesigner fiziksel veri modeli (`.pdm`) okuyucu.

Modeli lineage zincirinin **sol ucuna** bağlar: universe SQL'inden çıkardığımız
`tablo.kolon` göndermeleri, modeldeki gerçek tablo/kolon tanımlarıyla eşleşir.
Böylece *"modeldeki bu kolonu değiştirirsem hangi rapor kırılır?"* sorusu
cevaplanabilir hâle gelir.

Biçim **gerçek dosyalarla doğrulandı** (2026-08-30, 49 dosya · 391 tablo ·
8 738 kolon · 411 FK; PowerDesigner 16.7, hedef SAP IQ 16.0):

* Dosya XML'dir; `<?PowerDesigner … signature="PDM_DATA_MODEL_XML"?>` başlığı
  taşır ve üç ad alanı kullanır: ``o`` (nesne), ``a`` (öznitelik),
  ``c`` (koleksiyon).
* ``o:Table`` → ``a:Name``, ``a:Code``, ``a:Comment``, ``c:Columns``,
  ``c:Keys``, ``c:PrimaryKey``, ``c:Owner``
* ``o:Column`` → ``a:Name``, ``a:Code``, ``a:DataType``, ``a:Length``,
  ``a:Column.Mandatory``
* ``o:Key`` → ``c:Key.Columns`` içinde ``<o:Column Ref="oNNN"/>``
* ``o:Reference`` (yabancı anahtar) → ``c:ParentTable`` / ``c:ChildTable`` ve
  ``c:Joins`` içinde ``o:ReferenceJoin``. Uçlar ``o:Table`` **ya da**
  ``o:Shortcut`` olabilir (başka modeldeki tabloya gönderme).

**Ad mı, kod mu?** PowerDesigner'da her nesnenin iki adı vardır: ``Name``
(iş dili) ve ``Code`` (fiziksel). Ölçülen örnek: ``Name="KlavuzId"`` ama
``Code="KLAVUZID"``. Veri tabanında ve dolayısıyla universe SQL'inde **Code**
geçer; eşleşme bu yüzden **Code üzerinden** yapılır, `Name` yalnız etiket olarak
saklanır.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Iterable, Optional
from xml.etree import ElementTree as ET

from .textnorm import fold

# PowerDesigner ad alanları
NS_O, NS_A, NS_C = "object", "attribute", "collection"


def _t(ns: str, ad: str) -> str:
    return "{%s}%s" % (ns, ad)


@dataclass
class ModelColumn:
    """Modeldeki bir kolon. `name` fiziksel addır (Code)."""

    name: str                      # a:Code — eşleşme bununla yapılır
    label: str = ""                # a:Name — iş dilindeki ad
    data_type: str = ""
    length: str = ""
    mandatory: bool = False
    primary_key: bool = False
    comment: str = ""


@dataclass
class ModelTable:
    name: str                      # a:Code
    label: str = ""                # a:Name
    comment: str = ""
    owner: str = ""
    model: str = ""                # hangi .pdm dosyasından geldi
    columns: list[ModelColumn] = field(default_factory=list)
    primary_key: list[str] = field(default_factory=list)

    def column(self, ad: str) -> Optional[ModelColumn]:
        f = fold(ad)
        return next((c for c in self.columns if fold(c.name) == f), None)


@dataclass
class ModelReference:
    """Yabancı anahtar. Uçlar başka modeldeki tabloya da bakabilir."""

    name: str = ""
    parent_table: str = ""
    child_table: str = ""
    cardinality: str = ""
    #: (üst kolon, alt kolon) çiftleri
    joins: list[tuple[str, str]] = field(default_factory=list)
    model: str = ""


@dataclass
class DataModel:
    """Bir ya da daha çok `.pdm` dosyasından okunan model."""

    tables: list[ModelTable] = field(default_factory=list)
    references: list[ModelReference] = field(default_factory=list)
    #: okunan dosyalar → (model adı, hedef DBMS)
    sources: list[tuple[str, str, str]] = field(default_factory=list)
    #: okunamayan dosyalar → (yol, sebep). Sessizce atlamıyoruz.
    errors: list[tuple[str, str]] = field(default_factory=list)

    def table(self, ad: str) -> Optional[ModelTable]:
        f = fold(ad)
        return next((t for t in self.tables if fold(t.name) == f), None)

    @property
    def column_count(self) -> int:
        return sum(len(t.columns) for t in self.tables)

    def column_keys(self) -> set[str]:
        """`tablo.kolon` anahtar kümesi — lineage ile kesiştirmek için."""
        return {"%s.%s" % (fold(t.name), fold(c.name))
                for t in self.tables for c in t.columns}

    def summary(self) -> str:
        s = "%d model dosyası · %d tablo · %d kolon · %d yabancı anahtar" % (
            len(self.sources), len(self.tables), self.column_count,
            len(self.references))
        if self.errors:
            s += "  (⚠ %d dosya okunamadı)" % len(self.errors)
        return s


# --------------------------------------------------------------- okuma
def _metin(el: Optional[ET.Element], ns_ad: str) -> str:
    if el is None:
        return ""
    c = el.find(_t(NS_A, ns_ad))
    return (c.text or "").strip() if c is not None and c.text else ""


def _ref_id(el: Optional[ET.Element]) -> str:
    """`<c:X><o:Table Ref="o12"/></c:X>` → "o12" (Shortcut de olabilir)."""
    if el is None:
        return ""
    for c in el:
        r = c.get("Ref")
        if r:
            return r
    return ""


def parse_file(path: str) -> DataModel:
    """Tek bir `.pdm` dosyasını okur."""
    dm = DataModel()
    try:
        agac = ET.parse(path)
    except ET.ParseError as exc:
        dm.errors.append((path, "XML ayrıştırılamadı: %s" % exc))
        return dm
    kok = agac.getroot()
    dosya = os.path.basename(path)

    # Id → eleman (Ref çözümü için). Shortcut'lar da burada.
    by_id: dict[str, ET.Element] = {}
    for el in kok.iter():
        i = el.get("Id")
        if i:
            by_id[i] = el

    model_ad = ""
    hedef = ""
    m = kok.find(".//" + _t(NS_O, "Model"))
    if m is not None:
        model_ad = _metin(m, "Name")
    for sc in kok.iter(_t(NS_O, "Shortcut")):
        # DBMS kısayolu hedef veri tabanını söyler (ör. "SAP IQ 16.0")
        ad = _metin(sc, "Name")
        if ad and ("IQ" in ad or "Oracle" in ad or "SQL" in ad or "HANA" in ad):
            hedef = ad
            break
    dm.sources.append((path, model_ad or dosya, hedef))

    def tablo_kodu(ref: str) -> str:
        """Ref'i tablo koduna çevirir; Shortcut ise onun kodunu verir."""
        el = by_id.get(ref)
        if el is None:
            return ""
        return _metin(el, "Code") or _metin(el, "Name")

    # --- Tablolar ---
    kolon_kodu: dict[str, str] = {}          # kolon Id → kod
    for te in kok.iter(_t(NS_O, "Table")):
        if te.get("Id") is None:             # <o:Table Ref=…/> gönderme, tanım değil
            continue
        t = ModelTable(
            name=_metin(te, "Code") or _metin(te, "Name"),
            label=_metin(te, "Name"),
            comment=_metin(te, "Comment"),
            model=model_ad or dosya)
        sahip = te.find(_t(NS_C, "Owner"))
        if sahip is not None:
            t.owner = tablo_kodu(_ref_id(sahip))

        kolonlar = te.find(_t(NS_C, "Columns"))
        if kolonlar is not None:
            for ce in kolonlar.findall(_t(NS_O, "Column")):
                if ce.get("Id") is None:
                    continue
                kod = _metin(ce, "Code") or _metin(ce, "Name")
                kolon_kodu[ce.get("Id")] = kod
                t.columns.append(ModelColumn(
                    name=kod,
                    label=_metin(ce, "Name"),
                    data_type=_metin(ce, "DataType"),
                    length=_metin(ce, "Length"),
                    mandatory=_metin(ce, "Column.Mandatory") == "1",
                    comment=_metin(ce, "Comment")))

        # Birincil anahtar: c:PrimaryKey → o:Key Ref → c:Key.Columns
        pk_ref = _ref_id(te.find(_t(NS_C, "PrimaryKey")))
        anahtar = by_id.get(pk_ref) if pk_ref else None
        if anahtar is not None:
            sut = anahtar.find(_t(NS_C, "Key.Columns"))
            if sut is not None:
                for ce in sut:
                    kod = kolon_kodu.get(ce.get("Ref") or "", "")
                    if kod:
                        t.primary_key.append(kod)
        for c in t.columns:
            if fold(c.name) in {fold(x) for x in t.primary_key}:
                c.primary_key = True

        if t.name:
            dm.tables.append(t)

    # --- Yabancı anahtarlar ---
    for re_ in kok.iter(_t(NS_O, "Reference")):
        if re_.get("Id") is None:
            continue
        r = ModelReference(
            name=_metin(re_, "Name"),
            cardinality=_metin(re_, "Cardinality"),
            parent_table=tablo_kodu(_ref_id(re_.find(_t(NS_C, "ParentTable")))),
            child_table=tablo_kodu(_ref_id(re_.find(_t(NS_C, "ChildTable")))),
            model=model_ad or dosya)
        joins = re_.find(_t(NS_C, "Joins"))
        if joins is not None:
            def kolon_adi(ref: str) -> str:
                # Join'in ucu bu modelde tanımlı bir kolon olabileceği gibi
                # başka modeldeki kolona bakan bir Shortcut da olabilir;
                # ikisinde de Code alanı kodu verir.
                if ref in kolon_kodu:
                    return kolon_kodu[ref]
                el = by_id.get(ref)
                return (_metin(el, "Code") or _metin(el, "Name")) if el is not None else ""

            for j in joins.findall(_t(NS_O, "ReferenceJoin")):
                r.joins.append((
                    kolon_adi(_ref_id(j.find(_t(NS_C, "Object1")))),
                    kolon_adi(_ref_id(j.find(_t(NS_C, "Object2"))))))
        if r.parent_table or r.child_table:
            dm.references.append(r)

    return dm


def parse_path(path: str) -> DataModel:
    """Tek dosya ya da klasör (alt klasörler dâhil) okur, hepsini birleştirir.

    Aynı tablo birden çok modelde geçebilir (DWH'de boyut tabloları her konu
    alanına girer). Bu durumda **kolon sayısı en çok olan tanım** kazanır: bazı
    modellerde tablo yalnız birkaç kolonla, gönderme amaçlı duruyor olabilir;
    ilk görüleni almak eksik tanımı sabitler.
    """
    dm = DataModel()
    if os.path.isfile(path):
        yollar = [path]
    else:
        yollar = [os.path.join(r, f)
                  for r, _d, fs in os.walk(path)
                  for f in sorted(fs) if f.lower().endswith(".pdm")]

    en_iyi: dict[str, ModelTable] = {}
    for p in yollar:
        tek = parse_file(p)
        dm.errors.extend(tek.errors)
        dm.sources.extend(tek.sources)
        for t in tek.tables:
            k = fold(t.name)
            mevcut = en_iyi.get(k)
            if mevcut is None or len(t.columns) > len(mevcut.columns):
                en_iyi[k] = t
        dm.references.extend(tek.references)
    dm.tables = [en_iyi[k] for k in sorted(en_iyi)]
    return dm


# ------------------------------------------------------- lineage ile kesişim
@dataclass
class ModelMatch:
    """Modeldeki kolonların lineage'da kullanılıp kullanılmadığı."""

    #: modelde VE lineage'da olan `tablo.kolon`
    matched: list[str] = field(default_factory=list)
    #: lineage'da geçen ama modelde OLMAYAN — model eskimiş ya da universe kırık
    missing_in_model: list[str] = field(default_factory=list)
    #: modelde olan ama hiçbir universe'ün kullanmadığı — ölü şema adayı
    unused_in_bi: list[str] = field(default_factory=list)
    #: Karşılaştırılacak lineage verisi var mıydı? Universe içeriği okunmamışsa
    #: `False` olur ve "hiçbiri kullanılmıyor" sonucu ANLAMSIZDIR.
    comparable: bool = True

    @property
    def coverage(self) -> float:
        toplam = len(self.matched) + len(self.missing_in_model)
        return len(self.matched) / toplam if toplam else 0.0

    def summary(self) -> str:
        # Karşılaştıracak veri yokken "%0 kapsam · 2564 kolon kullanılmıyor"
        # demek, modelin tamamı ölüymüş gibi okunur. Doğrusu: ölçemedik.
        if not self.comparable:
            return ("kapsam ÖLÇÜLEMEDİ — universe içeriği okunmamış, "
                    "karşılaştırılacak kolon yok")
        return ("%d kolon eşleşti · %d lineage'da var modelde yok · "
                "%d modelde var BI'da kullanılmıyor  (kapsam %%%.0f)" % (
                    len(self.matched), len(self.missing_in_model),
                    len(self.unused_in_bi), 100 * self.coverage))


def match_columns(model: DataModel, used: Iterable[str]) -> ModelMatch:
    """Modeli, lineage'da geçen `tablo.kolon` anahtarlarıyla karşılaştırır.

    `used`: `LineageIndex.by_column` anahtarları (`fold(tablo).fold(kolon)`).
    """
    model_anahtar = model.column_keys()
    kullanilan = {k for k in used if k}
    m = ModelMatch(comparable=bool(kullanilan))
    if not m.comparable:
        # Universe içeriği okunmamış: karşılaştıracak hiçbir şey yok.
        # "Hepsi kullanılmıyor" listesi üretmiyoruz — yanlış alarm olur.
        return m
    m.matched = sorted(model_anahtar & kullanilan)
    m.missing_in_model = sorted(kullanilan - model_anahtar)
    m.unused_in_bi = sorted(model_anahtar - kullanilan)
    return m
