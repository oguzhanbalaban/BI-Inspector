"""Tüm envanterde tek kutudan arama.

«Bu kolon adı nerede geçiyor?» sorusunun cevabı bugüne kadar üç ayrı sayfayı
gezmeyi gerektiriyordu. Bu modül raporlardan SQL metnine kadar her şeyi tek
sorguda tarar ve nerede geçtiğini **türüne göre** döndürür.

Taranan yerler:

======================  ====================================================
Rapor                   adı ve CMS klasörü
Sorgu                   adı ve universe'ü
Rapor nesnesi           adı
Rapor değişkeni         adı ve dayandığı nesneler
Universe                adı, klasörü, bağlantısı
Universe nesnesi        adı, business layer klasörü, açıklaması
SELECT / WHERE          ham SQL metni
Tablo / kolon           data foundation adları
======================  ====================================================

Arama Türkçeye duyarlı kıvırma ile yapılır (`textnorm.fold`): "ILIK" ile
"ılık", "İşletme" ile "işletme" eşleşir.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import AnalysisResult
from .textnorm import fold

# Sonuç türleri
T_RAPOR = "Rapor"
T_SORGU = "Sorgu"
T_RAPOR_NESNE = "Rapor nesnesi"
T_DEGISKEN = "Rapor değişkeni"
T_UNIVERSE = "Universe"
T_UNI_NESNE = "Universe nesnesi"
T_SQL = "SQL"
T_TABLO = "Tablo"
T_KOLON = "Kolon"

#: Sonuç listesinde gösterim sırası — en somuttan en genele
SIRA = [T_RAPOR, T_SORGU, T_RAPOR_NESNE, T_DEGISKEN,
        T_UNIVERSE, T_UNI_NESNE, T_SQL, T_TABLO, T_KOLON]


@dataclass
class Hit:
    """Tek bir arama sonucu."""

    kind: str
    label: str
    context: str = ""          # nerede bulundu (rapor/universe yolu)
    detail: str = ""           # eşleşen metin parçası


@dataclass
class SearchResult:
    query: str = ""
    hits: list[Hit] = field(default_factory=list)
    truncated: bool = False

    def by_kind(self) -> dict[str, list[Hit]]:
        out: dict[str, list[Hit]] = {}
        for h in self.hits:
            out.setdefault(h.kind, []).append(h)
        return out

    def summary(self) -> str:
        gruplar = self.by_kind()
        if not self.hits:
            return "sonuç yok"
        parcalar = ["%d %s" % (len(gruplar[k]), k.lower())
                    for k in SIRA if k in gruplar]
        s = "%d sonuç: " % len(self.hits) + ", ".join(parcalar)
        if self.truncated:
            s += "  (üst sınıra ulaşıldı)"
        return s


def _kirp(metin: str, arama: str, genislik: int = 70) -> str:
    """Eşleşmenin çevresinden okunur bir parça keser."""
    m = fold(metin)
    i = m.find(arama)
    if i < 0:
        return metin[:genislik]
    bas = max(0, i - genislik // 3)
    parca = metin[bas:bas + genislik]
    return ("…" if bas else "") + parca.strip() + ("…" if bas + genislik < len(metin) else "")


def search(result: AnalysisResult, query: str, limit: int = 800) -> SearchResult:
    """Envanterin tamamında `query` arar."""
    res = SearchResult(query=query)
    q = fold(query)
    if not q or result is None:
        return res

    def ekle(kind, label, context="", detail="") -> bool:
        """Sınıra ulaşıldıysa False döner (arama durur)."""
        if len(res.hits) >= limit:
            res.truncated = True
            return False
        res.hits.append(Hit(kind, label, context, detail))
        return True

    # --- Raporlar, sorgular, nesneler, değişkenler ---
    for rapor in result.reports or ():
        if q in fold(rapor.name) or q in fold(rapor.folder):
            if not ekle(T_RAPOR, rapor.name, rapor.folder):
                return res
        for sorgu in rapor.queries or ():
            if q in fold(sorgu.name) or q in fold(sorgu.universe):
                if not ekle(T_SORGU, sorgu.name,
                            "%s ▸ %s" % (rapor.name, sorgu.universe)):
                    return res
            for o in sorgu.objects or ():
                if q in fold(o.name):
                    if not ekle(T_RAPOR_NESNE, o.name,
                                "%s ▸ %s" % (rapor.name, sorgu.name),
                                o.qualification):
                        return res
        for v in rapor.variables or ():
            gövde = v.name + " " + " ".join(getattr(v, "refs", ()) or ())
            if q in fold(gövde) or q in fold(getattr(v, "formula", "")):
                if not ekle(T_DEGISKEN, v.name, rapor.name,
                            ", ".join(getattr(v, "refs", ()) or ())):
                    return res

    # --- Universe'ler ---
    for uni in result.universe_defs or ():
        if (q in fold(uni.name) or q in fold(uni.folder)
                or any(q in fold(c) for c in uni.connections or ())):
            if not ekle(T_UNIVERSE, uni.name, uni.folder,
                        ", ".join(uni.connections or ())):
                return res

        for uo in uni.objects or ():
            ad, klasor = uo.get("name", ""), uo.get("folder", "")
            etiket = (klasor + "\\" if klasor else "") + ad
            if q in fold(ad) or q in fold(klasor) or q in fold(uo.get("description", "")):
                if not ekle(T_UNI_NESNE, etiket, uni.name,
                            uo.get("description", "") or uo.get("kind", "")):
                    return res
            sql = (uo.get("select") or "") + " " + (uo.get("where") or "")
            if q in fold(sql):
                if not ekle(T_SQL, etiket, uni.name, _kirp(sql, q)):
                    return res

        for ti in uni.table_infos or ():
            tad = ti.get("name", "")
            if q in fold(tad):
                if not ekle(T_TABLO, tad, uni.name,
                            "%d kolon" % len(ti.get("columns") or ())):
                    return res
            for c in ti.get("columns") or ():
                kad = c.get("name", "")
                if q in fold(kad):
                    if not ekle(T_KOLON, "%s.%s" % (tad, kad), uni.name,
                                c.get("dataType", "")):
                        return res

    # Tür sırasına göre diz (girdi sırası tür içinde korunur)
    sira = {k: i for i, k in enumerate(SIRA)}
    res.hits.sort(key=lambda h: sira.get(h.kind, 99))
    return res
