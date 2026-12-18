"""Veri modelleri: bir WebI raporundan çıkarılan nesne/sorgu/rapor yapıları."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


# Nesne niteliği (WebI qualification)
DIMENSION = "Dimension"
MEASURE = "Measure"
ATTRIBUTE = "Detail/Attribute"


@dataclass
class WebiObject:
    """Bir sorguda kullanılan tek bir universe nesnesi."""

    name: str
    qualification: str = DIMENSION       # Dimension | Measure | Detail/Attribute
    data_type: str = ""                  # String | Number | DateTime
    aggregation: str = ""                # Sum, Count, ... (yalnız measure'larda)
    identifier: str = ""                 # QuerySpec içindeki teknik kimlik
    description: str = ""                # Universe'teki açıklama (varsa)
    universe: str = ""                   # Ait olduğu universe (kolaylık için)
    query_name: str = ""                 # Ait olduğu sorgu adı
    report_name: str = ""                # Ait olduğu rapor adı
    folder: str = ""                     # Raporun CMS klasör yolu (LCMBIAR'dan)
    qual_source: str = ""                # niteliğin kaynağı: wdm | qs | vote | "" (varsayılan)


@dataclass
class Query:
    """Bir WebI raporundaki tek bir veri sağlayıcı (data provider / sorgu)."""

    name: str
    universe: str = ""
    universe_file: str = ""
    universe_folder: str = ""
    objects: list[WebiObject] = field(default_factory=list)
    filters: list[str] = field(default_factory=list)

    @property
    def dimensions(self) -> list[WebiObject]:
        return [o for o in self.objects if o.qualification == DIMENSION]

    @property
    def measures(self) -> list[WebiObject]:
        return [o for o in self.objects if o.qualification == MEASURE]


@dataclass
class Report:
    """Tek bir WebI raporu (.wid) — bir veya daha çok sorgudan oluşur."""

    name: str
    source_path: str = ""
    folder: str = ""                                       # CMS klasör yolu (LCMBIAR'dan)
    queries: list[Query] = field(default_factory=list)
    report_tabs: list[str] = field(default_factory=list)   # belge içindeki rapor sekmeleri
    universe_cuids: list[str] = field(default_factory=list)  # SI_DSL_UNIVERSE (indeksten)
    variables: list = field(default_factory=list)           # ReportVariable (reportspec)
    used_objects: list[str] = field(default_factory=list)   # raporda FİİLEN kullanılan nesne adları
    unresolved_codes: list[str] = field(default_factory=list)  # çözülemeyen nesne kodları
    error: Optional[str] = None

    @property
    def universes(self) -> list[str]:
        seen: list[str] = []
        for q in self.queries:
            if q.universe and q.universe not in seen:
                seen.append(q.universe)
        return seen

    @property
    def all_objects(self) -> list[WebiObject]:
        out: list[WebiObject] = []
        for q in self.queries:
            out.extend(q.objects)
        return out


def resolve_aliases(table_infos: list) -> list:
    """Alias tabloların eksik kolon/PK bilgisini kaynak tablodan tamamlar.

    NEDEN: Semantic Layer SDK'da `AliasTable` arayüzü yalnız
    `getAliasedTable()` ekler — kolonlar, birincil anahtar, şema sahibi ve
    türetilmiş tablo ifadesi KAYNAK tabloda durur. Bu yüzden alias tablolar
    diyagramda bomboş kutu olarak çıkıyordu.

    Java tarafı (`UniverseReader`) artık devralarak okuyor; burası daha önce
    okunmuş `.wiproj` / `.wiuni` dosyaları ve eski sürümle üretilmiş veriler
    için aynı tamamlamayı yapar. Listeyi yerinde değiştirir ve döndürür.
    """
    ada = {t.get("name", ""): t for t in (table_infos or []) if t.get("name")}
    for ti in table_infos or []:
        if ti.get("kind") != "alias" or ti.get("columns"):
            continue
        kaynak, gorulen = ada.get(ti.get("aliasOf", "")), {ti.get("name", "")}
        # Alias zinciri: alias -> alias -> gerçek tablo (döngüye karşı korumalı)
        while (kaynak is not None and not kaynak.get("columns")
               and kaynak.get("name") not in gorulen):
            gorulen.add(kaynak.get("name", ""))
            kaynak = ada.get(kaynak.get("aliasOf", ""))
        if kaynak is None or not kaynak.get("columns"):
            continue
        ti["columns"] = [dict(c) for c in kaynak["columns"]]
        ti["primaryKey"] = list(kaynak.get("primaryKey") or [])
        for alan in ("owner", "qualifier", "expression", "description"):
            if not ti.get(alan):
                ti[alan] = kaynak.get(alan, "")
        ti["inherited"] = True
    return table_infos


@dataclass
class UniverseInfo:
    """Arşivde bulunan bir universe (.unx) hakkında okunabilen bilgiler.

    NOT: Universe'ün İÇERİĞİ (data foundation tabloları/kolonları ve business
    layer SQL ifadeleri) SAP tarafından CMS anahtarına bağlı olarak şifrelenir
    (.dfx/.blx içindeki 'Cipher' akışı). Bu yüzden tablo/kolon eşlemesi
    çevrimdışı okunamaz; burada yalnızca şifresiz üst veriler tutulur.
    """

    name: str
    cuid: str = ""
    folder: str = ""                 # CMS klasör yolu
    connections: list[str] = field(default_factory=list)   # ör. ["DWH"]
    data_foundation: str = ""        # ör. "Olay.dfx"
    size: int = 0
    encrypted: bool = True           # içerik şifreli mi (neredeyse her zaman)
    description: str = ""            # CMS'teki açıklama
    owner: str = ""                  # sahibi (SI_OWNER)
    created: str = ""                # oluşturma zamanı
    updated: str = ""                # son güncelleme zamanı
    kind: str = ""                   # DSL.Universe / DSL.MetaDataFile …
    archive: str = ""                # bulunduğu .lcmbiar/.biar dosyasının yolu
    entry: str = ""                  # arşiv içindeki konumu (a.lcmbiar!x.005!y.001)

    # --- CMS'e bağlanılınca doldurulan içerik (bkz. UniverseReader) ---
    objects: list[dict] = field(default_factory=list)
    """Business layer nesneleri. Her biri:
    {folder, name, kind, select, where, dataType, projection}"""
    tables: dict[str, list[str]] = field(default_factory=dict)
    """Data foundation: tablo adı → ["KOLON:tip", …] (basit/geriye uyumlu biçim)"""

    # --- şema diyagramı için zengin biçim (UniverseReader'dan) ---
    table_infos: list[dict] = field(default_factory=list)
    """Her tablo: {name, kind, owner, qualifier, description, expression,
    aliasOf, primaryKey[], columns[{name, dataType, nullable, signed,
    visible, primaryKey}]}"""
    joins: list[dict] = field(default_factory=list)
    """Tablolar arası join: {id, left, right, cardinality, outerType,
    shortcut, expression}. Diyagramın kenarları."""
    contexts: list[dict] = field(default_factory=list)
    """Context: {name, description, joins[id]}. Bir data foundation'da
    birden çok yıldız şeması olabilir; context'ler onları ayırır."""

    settings: dict = field(default_factory=dict)
    """Business layer ayarları: açıklama, sorgu sınırları (satır/süre), alt
    sorgu ve birleşik sorgu izinleri, görünümler."""
    parameters: list[dict] = field(default_factory=list)
    """Universe istemleri (prompt): {name, promptText, dataType, prompted, …}"""
    lovs: list[dict] = field(default_factory=list)
    """Değer listeleri: {name, kind, hidden, description}"""
    navigation_paths: list[dict] = field(default_factory=list)
    """Özel hiyerarşiler: {name, description, dimensions[]}"""
    aggregates: list[dict] = field(default_factory=list)
    """Toplama uyumsuzlukları: {table, objects[]}"""

    views: list[dict] = field(default_factory=list)
    """Data foundation görünümleri — IDT'deki hâliyle. İlki master view.
    {name, description, master, tables[{name, state, x, y, w}]}
    `x/y/w` IDT'de tablonun bırakıldığı KONUM; diyagram bunlarla birebir
    aynı yerleşimde çizilebiliyor."""
    df_settings: dict = field(default_factory=dict)
    """Data foundation ayarları: {cartesian, multiSql, neutralJoins}"""

    @property
    def has_views(self) -> bool:
        """IDT konumlarıyla çizilebilecek bir görünüm var mı?"""
        return any(v.get("tables") for v in (self.views or []))

    @property
    def has_schema(self) -> bool:
        """Şema diyagramı çizilebilecek kadar bilgi var mı?"""
        return bool(self.table_infos)
    content_error: str = ""          # içerik okunamadıysa nedeni
    content_source: str = ""         # "local" (arşivdeki .unx) / "cms"

    @property
    def has_content(self) -> bool:
        """Universe içeriği (nesne/tablo) okunmuş mu?"""
        return bool(self.objects or self.tables)


@dataclass
class AnalysisResult:
    """Bir dosya/klasör analizinin tüm sonucu."""

    reports: list[Report] = field(default_factory=list)
    source: str = ""
    notes: list[str] = field(default_factory=list)   # kullanıcıya gösterilecek uyarı/bilgiler
    universe_defs: list[UniverseInfo] = field(default_factory=list)  # arşivdeki universe'ler
    connections: list[str] = field(default_factory=list)             # veri bağlantıları

    @property
    def all_objects(self) -> list[WebiObject]:
        out: list[WebiObject] = []
        for r in self.reports:
            out.extend(r.all_objects)
        return out

    @property
    def universes(self) -> list[str]:
        seen: list[str] = []
        for r in self.reports:
            for u in r.universes:
                if u not in seen:
                    seen.append(u)
        return seen
