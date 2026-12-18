"""Göç envanteri — WebI'dan Power BI / Tableau'ya taşımanın kapsamı.

Bir göç kararının ilk sorusu her zaman aynıdır: **ne kadar iş var?** Bu
soruya "300 rapor" diye cevap vermek yanıltıcıdır; 300 raporun bir kısmı
ölüdür, bir kısmı birbirinin kopyasıdır, bir kısmı da tek bir paylaşılan
veri kümesinden beslenebilir. Bu modül farkı ölçer.

Ürettiği dört liste:

1. **Rapor envanteri** — her rapor için taşıma yükü: kaç sorgu, kaç nesne
   çekiliyor, kaçı gerçekten kullanılıyor, kaç değişken, kaç sekme.
2. **Paylaşılan anlam katmanı** — universe nesneleri, *kaç rapor kullanıyor*
   sırasıyla. Power BI'da tek bir semantic model'e dönüşecek çekirdek budur;
   en çok kullanılan nesne en önce taşınır.
3. **Taşınmayacaklar** — hiçbir raporun kullanmadığı universe nesneleri ve
   çekilip raporda hiç kullanılmayan nesneler. Göçün en ucuz kazancı: bunları
   taşımamak.
4. **Elle çevrilecekler** — hedef üründe doğrudan karşılığı olmayan BO'ya
   özgü yapılar: ``@Prompt``, ``@Aggregate_Aware``, ``@Variable``, context'ler
   ve rapor değişkeni formülleri.

**Dürüstlük sınırı.** Bu envanter "hangi rapor gerçekten AÇILIYOR" sorusunu
CEVAPLAYAMAZ — o bilgi auditing veritabanındadır, elimizde yoktur. Burada
"kullanılmıyor" denen şey **yapısal** kullanımdır (hiçbir raporun referans
vermediği nesne), *"kimse açmıyor"* değil. `MigrationInventory.caveats`
bunu her çıktıda yazılı olarak taşır; rapor bu uyarı olmadan üretilmez.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from . import lineage as L
from .models import AnalysisResult
from .textnorm import fold

#: Hedef üründe doğrudan karşılığı olmayan BO yapıları.
#: Anahtarlar `@` İÇERMEZ — desendeki yakalama grubu da içermiyor; ikisi
#: ayrışırsa arama sessizce hep boş döner (bir kez oldu, test yakaladı).
BO_YAPILARI = {
    "prompt": ("@Prompt — kullanıcıdan istem",
               "Power BI'da parametre / Tableau'da parameter olarak yeniden "
               "kurulmalı; varsayılan ve değer listesi elle taşınır."),
    "aggregate_aware": ("@Aggregate_Aware — toplama tablosu seçimi",
                        "Hedefte karşılığı yok. Ya en ayrıntılı tabloya "
                        "indirgenir ya da hedefte kendi toplama stratejisi "
                        "kurulur; performans kararı yeniden alınmalıdır."),
    "variable": ("@Variable — oturum değişkeni",
                 "BOUSER gibi oturum değerleri hedefte satır düzeyi güvenlik "
                 "(RLS) kuralına dönüşür."),
    "where": ("@Where — başka nesnenin koşulu",
              "Çözülüp hedefte ölçü/filtre olarak yeniden yazılır."),
}

_YAPI_DESENI = re.compile(
    r"@(prompt|aggregate_aware|variable|where)\b", re.IGNORECASE)


@dataclass
class ReportLoad:
    """Tek bir raporun taşıma yükü."""

    name: str
    folder: str = ""
    queries: int = 0
    universes: int = 0
    objects_fetched: int = 0
    objects_used: int = 0
    variables: int = 0
    tabs: int = 0
    #: Çekilip raporda hiç kullanılmayan nesne adları
    wasted: list[str] = field(default_factory=list)
    #: Elle çevrilmesi gereken yapılar (etiket listesi)
    manual: list[str] = field(default_factory=list)
    #: Universe kullanmayan sorgu adları (serbest SQL / dış kaynak).
    #: Göçte en pahalı kalemdir: SQL'i okuyup hedefte sıfırdan kurmak gerekir.
    freehand: list[str] = field(default_factory=list)

    @property
    def waste_ratio(self) -> float:
        return len(self.wasted) / self.objects_fetched if self.objects_fetched else 0.0

    @property
    def effort(self) -> str:
        """Kaba taşıma yükü. Ölçüye dayanır, tahmine değil — ama **kaba**dır:
        formülün karmaşıklığını değil sayısını görür."""
        # Serbest SQL ağır basar: anlam katmanı yok, sorgu hedefte sıfırdan
        # kurulur ve doğruluğu kimse çapraz denetleyemez.
        puan = (self.queries * 2 + self.variables + self.tabs
                + self.objects_used // 5 + len(self.manual) * 3
                + len(self.freehand) * 6)
        if puan >= 25:
            return "yüksek"
        if puan >= 10:
            return "orta"
        return "düşük"


@dataclass
class SharedObject:
    """Paylaşılan anlam katmanı adayı: bir universe nesnesi ve kaç rapor kullanıyor."""

    universe: str
    folder: str
    name: str
    kind: str = ""
    reports: list[str] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)

    @property
    def shared(self) -> bool:
        """Birden çok rapor kullanıyorsa göçte tek yerde tanımlanmalıdır."""
        return len(self.reports) > 1


@dataclass
class MigrationInventory:
    reports: list[ReportLoad] = field(default_factory=list)
    shared: list[SharedObject] = field(default_factory=list)
    #: Hiçbir raporun kullanmadığı universe nesneleri — taşınmaz
    dead_objects: list[SharedObject] = field(default_factory=list)
    #: Elle çevrilecek yapılar: (etiket, nerede, ne yapmalı)
    manual_items: list[tuple[str, str, str]] = field(default_factory=list)
    #: Göç sırasında hedefte kurulacak kaynak tablolar
    tables: list[str] = field(default_factory=list)
    #: Her çıktıda görünmesi gereken sınırlar
    caveats: list[str] = field(default_factory=list)

    def by_effort(self, seviye: str) -> list[ReportLoad]:
        return [r for r in self.reports if r.effort == seviye]

    def summary(self) -> str:
        pay = sum(1 for s in self.shared if s.shared)
        israf = sum(len(r.wasted) for r in self.reports)
        serbest = sum(len(r.freehand) for r in self.reports)
        s = ("%d rapor (%d yüksek · %d orta · %d düşük yük) · "
             "%d universe nesnesi taşınacak (%d'i paylaşılan) · "
             "%d nesne taşınmayacak · %d çekilip kullanılmayan nesne · "
             "%d elle çevrilecek yapı" % (
                 len(self.reports), len(self.by_effort("yüksek")),
                 len(self.by_effort("orta")), len(self.by_effort("düşük")),
                 len(self.shared), pay, len(self.dead_objects), israf,
                 len(self.manual_items)))
        if serbest:
            s += "  ⚠ %d sorgu universe kullanmıyor (izlenemiyor)" % serbest
        return s


def _bo_yapilari(metin: str) -> list[str]:
    return sorted({BO_YAPILARI[m.group(1).lower()][0]
                   for m in _YAPI_DESENI.finditer(metin or "")
                   if m.group(1).lower() in BO_YAPILARI})


def build(result: AnalysisResult, index: Optional[L.LineageIndex] = None
          ) -> MigrationInventory:
    """Göç envanterini kurar."""
    if index is None:
        index = L.build_index(result)
    env = MigrationInventory()

    icerikli = [u for u in (result.universe_defs or ()) if u.objects]
    env.caveats.append(
        "“Kullanılmıyor” burada YAPISAL kullanımdır: hiçbir raporun referans "
        "vermediği nesne demektir. “Kimse açmıyor” DEĞİLDİR — o bilgi "
        "auditing veritabanındadır ve bu analizde yoktur.")
    if not icerikli:
        env.caveats.append(
            "Hiçbir universe'ün içeriği okunmamış: nesnelerin SQL'i, "
            "dayandıkları tablolar ve @Prompt/@Aggregate_Aware gibi elle "
            "çevrilecek yapılar GÖRÜLEMEDİ. Kaynak tablo listesi ve "
            "“elle çevrilecekler” bölümü bu yüzden eksiktir.")
    elif len(icerikli) < len(result.universe_defs or ()):
        env.caveats.append(
            "%d universe'ün %d tanesinin içeriği okunmuş; okunmayanların "
            "nesneleri kapsam dışıdır." % (len(result.universe_defs or ()),
                                           len(icerikli)))
    if index.unparsed:
        env.caveats.append(
            "%d nesnenin SQL'i çözülemedi; kaynak tablo listesi eksik olabilir."
            % len(index.unparsed))

    # Universe kullanmayan sorgular hem rapor yüküne hem uyarılara girer
    yonetissiz = index.ungoverned_queries()
    if yonetissiz:
        env.caveats.append(
            "%d sorgu universe kullanmıyor (serbest SQL ya da dış kaynak). "
            "Bu sorguların dayandığı tablolar BU ARAÇLA İZLENEMEZ — anlam "
            "katmanını atlıyorlar. Aşağıdaki kaynak tablo listesi ve etki "
            "analizi onları KAPSAMAZ; göçte SQL'lerinin elle okunması gerekir."
            % len(yonetissiz))

    # --- 1) Rapor envanteri ---
    for rep in result.reports or ():
        cekilen = list(rep.all_objects)
        kullanilan = set(fold(x) for x in (rep.used_objects or ()))
        yuk = ReportLoad(
            name=rep.name, folder=rep.folder or "",
            queries=len(rep.queries or ()),
            universes=len(rep.universes),
            objects_fetched=len(cekilen),
            objects_used=(len(kullanilan) if kullanilan else len(cekilen)),
            variables=len(rep.variables or ()),
            tabs=len(rep.report_tabs or ()))
        if kullanilan:
            # Kullanım bilgisi YOKSA (rapor içi okunamamışsa) israf listesi
            # üretmiyoruz — "hepsi israf" demek olurdu.
            yuk.wasted = sorted({o.name for o in cekilen
                                 if fold(o.name) not in kullanilan})
        for v in rep.variables or ():
            yuk.manual.extend(_bo_yapilari(getattr(v, "formula", "")))
        yuk.manual = sorted(set(yuk.manual))
        yuk.freehand = sorted({q.name for r, q, _n in yonetissiz
                               if r is rep})
        env.reports.append(yuk)
    env.reports.sort(key=lambda r: (-len(r.wasted), r.folder, r.name))

    # --- 2/3) Universe nesneleri: paylaşılan, ölü, kaynak tablolar ---
    tablolar: set[str] = set()
    for uk, uni in index.universes.items():
        for uo in uni.objects or ():
            ad, klasor = uo.get("name", ""), uo.get("folder", "")
            if not ad:
                continue
            kullananlar = sorted({m.report.name
                                  for m in index.where_used(uni.name, ad, klasor)})
            an = index.object_sql.get((uk, fold(klasor), fold(ad)))
            kolonlar = sorted({r.key.upper() for r in an.refs}) if an else []
            for k in kolonlar:
                tablolar.add(k.split(".", 1)[0])
            nesne = SharedObject(universe=uni.name, folder=klasor, name=ad,
                                 kind=uo.get("kind", ""), reports=kullananlar,
                                 columns=kolonlar)
            (env.shared if kullananlar else env.dead_objects).append(nesne)

            # --- 4) Elle çevrilecekler ---
            metin = (uo.get("select") or "") + " " + (uo.get("where") or "")
            for m in _YAPI_DESENI.finditer(metin):
                anahtar = m.group(1).lower()
                if anahtar not in BO_YAPILARI:
                    continue
                etiket, ne_yapmali = BO_YAPILARI[anahtar]
                yer = "%s ▸ %s%s" % (uni.name, (klasor + "\\") if klasor else "", ad)
                if (etiket, yer, ne_yapmali) not in env.manual_items:
                    env.manual_items.append((etiket, yer, ne_yapmali))

        if uni.contexts:
            env.manual_items.append((
                "Context — join yolu ayrımı", uni.name,
                "Hedefte context kavramı yok. Her context ayrı bir ilişki "
                "tablosu/veri kümesi olarak kurulur; tek modelde birleştirmek "
                "yanlış toplama üretir."))

    # En çok kullanılan önce: göçte önce paylaşılan çekirdek taşınır
    env.shared.sort(key=lambda s: (-len(s.reports), s.universe, s.folder, s.name))
    env.dead_objects.sort(key=lambda s: (s.universe, s.folder, s.name))
    env.tables = sorted(tablolar)
    env.manual_items.sort()
    return env
