"""Universe kalite denetimi — IDT'nin *Check Integrity*'sinin CMS'siz kısmı.

Yol haritası madde 5. Buradaki denetimler **elimizdeki veriyle kanıtlanabilir**
olanlarla sınırlıdır; tahmine dayalı "kod kokusu" üretilmez. Her bulgu bir
önem derecesi ve *ne yapmalı* ipucu taşır.

Önem dereceleri:

``yüksek``
    Yanlış SAYI üretebilir ya da sorguyu kırar. Kardinalitesi tanımsız join,
    şemada karşılığı olmayan kolon, **context'siz join döngüsü**, **join'siz
    ada tablo** ve **toplaması olmayan ölçü** buraya girer. Bunların ortak
    yanı sinsiliktir: sorgu çalışır, hata çıkmaz, sayı yanlış olur.
``orta``
    Bakımı ve güveni zorlaştırır: birincil anahtarsız tablo, yinelenmiş nesne,
    farklı klasörlerde aynı adı taşıyan nesneler.
``düşük``
    Belge/standart eksiği: açıklamasız nesne, adlandırma aykırısı.

**Adlandırma denetimi hakkında:** dışarıdan bir "doğru yazım" dayatılmaz.
Universe'ün nesne adlarındaki baskın yazım biçimi ölçülür ve yalnız ondan
sapanlar bildirilir; ortada baskın bir biçim yoksa (ya da nesne sayısı
istatistik için azsa) denetim susar. Aksi hâlde bu, kanıt değil kanaat olurdu.

Denetim yalnız **içeriği okunmuş** universe'ler için anlamlıdır; okunmamışsa
o universe atlanır (yoksa her şey "eksik" görünürdü).
"""

from __future__ import annotations

import re

from dataclasses import dataclass, field

from . import sqlrefs
from .models import AnalysisResult, UniverseInfo
from .textnorm import fold

YUKSEK, ORTA, DUSUK = "yüksek", "orta", "düşük"

# Denetim kodları — arayüz ve testler bunlarla konuşur
K_JOIN_KARD = "join.kardinalite_yok"
K_TABLO_PK = "tablo.pk_yok"
K_TABLO_KULLANILMAZ = "tablo.kullanilmiyor"
K_NESNE_ACIKLAMA = "nesne.aciklama_yok"
K_NESNE_SQL_BOS = "nesne.sql_bos"
K_NESNE_YINELENMIS = "nesne.yinelenmis_sql"
K_KOLON_YOK = "kolon.semada_yok"


@dataclass
class Finding:
    """Tek bir denetim bulgusu."""

    code: str
    severity: str
    universe: str
    target: str
    message: str
    hint: str = ""


@dataclass
class LintReport:
    findings: list[Finding] = field(default_factory=list)
    #: Denetlenen universe adları (içeriği okunmuş olanlar)
    checked: list[str] = field(default_factory=list)
    #: İçeriği okunmadığı için atlananlar
    skipped: list[str] = field(default_factory=list)
    #: `checked` neyin listesi — özet satırında görünür ("universe" / "model dosyası")
    scope_label: str = "universe"

    def by_severity(self, severity: str) -> list[Finding]:
        return [f for f in self.findings if f.severity == severity]

    def counts(self) -> dict[str, int]:
        return {s: len(self.by_severity(s)) for s in (YUKSEK, ORTA, DUSUK)}

    def summary(self) -> str:
        c = self.counts()
        return "%d %s denetlendi · %d yüksek · %d orta · %d düşük" % (
            len(self.checked), self.scope_label, c[YUKSEK], c[ORTA], c[DUSUK])


def _check_universe(uni: UniverseInfo, out: list[Finding]) -> None:
    ad = uni.name
    nesneler = uni.objects or []

    # --- Join'ler: kardinalitesi tanımsız olan yanlış toplama üretir ---
    for j in uni.joins or ():
        if not (j.get("cardinality") or "").strip():
            out.append(Finding(
                K_JOIN_KARD, YUKSEK, ad,
                "%s ↔ %s" % (j.get("left", "?"), j.get("right", "?")),
                "Join'in kardinalitesi tanımsız",
                "IDT'de kardinaliteyi belirleyin; tanımsız join yanlış "
                "toplama (fan trap / chasm trap) üretebilir."))

    # --- Tablolar ---
    kullanilan_tablolar: set[str] = set()
    # Harita bir kez kurulur (bkz. sqlrefs.object_maps — karesel maliyet tuzağı)
    haritalar = sqlrefs.object_maps(nesneler)
    for uo in nesneler:
        an = sqlrefs.analyze((uo.get("select") or "") + "\n" + (uo.get("where") or ""),
                             nesneler, haritalar)
        for r in an.refs:
            kullanilan_tablolar.add(fold(r.table))
    for j in uni.joins or ():
        for uc in ("left", "right"):
            if j.get(uc):
                kullanilan_tablolar.add(fold(j[uc]))

    for ti in uni.table_infos or ():
        tad = ti.get("name", "")
        if not tad:
            continue
        if not (ti.get("primaryKey") or []):
            out.append(Finding(
                K_TABLO_PK, ORTA, ad, tad,
                "Tablonun birincil anahtarı tanımsız",
                "PK olmadan IDT join önerisi ve bütünlük denetimi çalışmaz."))
        if fold(tad) not in kullanilan_tablolar:
            out.append(Finding(
                K_TABLO_KULLANILMAZ, ORTA, ad, tad,
                "Tablo hiçbir nesnede ve join'de geçmiyor",
                "Data foundation'da duruyor ama kullanılmıyor; kaldırılabilir."))

    # --- Nesneler ---
    sql_sahipleri: dict[str, list[str]] = {}
    for uo in nesneler:
        nad = uo.get("name", "")
        klasor = uo.get("folder", "")
        etiket = (klasor + "\\" if klasor else "") + nad
        if not (uo.get("description") or "").strip():
            out.append(Finding(
                K_NESNE_ACIKLAMA, DUSUK, ad, etiket,
                "Nesnenin açıklaması yok",
                "Rapor yazan kullanıcı nesnenin ne anlama geldiğini göremez."))
        sql = (uo.get("select") or "").strip()
        if not sql:
            out.append(Finding(
                K_NESNE_SQL_BOS, YUKSEK, ad, etiket,
                "Nesnenin SELECT ifadesi boş",
                "Bu nesneyi kullanan sorgu çalışmayabilir."))
        else:
            sql_sahipleri.setdefault(" ".join(sql.split()).lower(), []).append(etiket)

    for sql, sahipler in sql_sahipleri.items():
        if len(sahipler) > 1:
            out.append(Finding(
                K_NESNE_YINELENMIS, ORTA, ad, ", ".join(sorted(sahipler)),
                "%d nesne aynı SQL'e sahip" % len(sahipler),
                "Yinelenmiş nesne; hangisinin kullanılacağı belirsizleşir. "
                "SQL: " + (sql[:90] + "…" if len(sql) > 90 else sql)))

    _check_universe_ek(uni, out, kullanilan_tablolar)


def check(result: AnalysisResult, index=None) -> LintReport:
    """Analiz sonucundaki universe'leri denetler.

    `index` verilirse (bir `lineage.LineageIndex`), şemada karşılığı olmayan
    kolon bulguları da eklenir — o hesap zaten orada yapılıyor, tekrarlanmaz.
    """
    rapor = LintReport()
    for uni in result.universe_defs or ():
        if not uni.objects and not uni.table_infos:
            rapor.skipped.append(uni.name)
            continue
        rapor.checked.append(uni.name)
        _check_universe(uni, rapor.findings)

    if index is not None:
        for uni, uo, ref in index.orphan_columns():
            klasor = uo.get("folder", "")
            rapor.findings.append(Finding(
                K_KOLON_YOK, YUKSEK, uni.name,
                (klasor + "\\" if klasor else "") + uo.get("name", ""),
                "SQL'deki %s data foundation'da yok" % ref,
                "Sorgu çalışma anında hata verir; kolon adı değişmiş olabilir."))

    # Önem sırasına göre: yüksek önce, sonra universe ve hedef adına göre
    sira = {YUKSEK: 0, ORTA: 1, DUSUK: 2}
    rapor.findings.sort(key=lambda f: (sira.get(f.severity, 9), f.universe, f.code, f.target))
    return rapor


# ------------------------------------------------- ek universe denetimleri
# Bu beş denetim de kanıta dayanır: hepsinin girdisi universe'ün KENDİ
# içeriğidir, dışarıdan varsayılan bir "standart" getirilmez.
K_JOIN_DONGU = "join.dongu"
K_JOIN_DONGU_COK = "join.dongu_cok"
K_TABLO_BAGLANTISIZ = "tablo.baglantisiz"

#: Bir universe için listelenecek en çok döngü sayısı. Aşılırsa kalanların
#: SAYISI ayrıca bildirilir — sınır, bilgiyi gizlemek için değil, raporu
#: okunur tutmak için.
DONGU_SINIRI = 25
K_OLCU_TOPLAMASIZ = "olcu.toplamasiz"
K_NESNE_AYNI_AD = "nesne.ayni_ad"
K_NESNE_ADLANDIRMA = "nesne.adlandirma"

#: SELECT içinde toplama sayılan işlevler
_TOPLAMA = ("sum", "count", "avg", "min", "max", "stddev", "variance",
            "median", "first_value", "last_value")


def _dongu_bul(joins: list[dict]) -> list[list[dict]]:
    """Join grafındaki temel döngüler.

    Birleştir-bul (union-find) ile bir kapsayan orman kurulur; ormana
    girmeyen her kenar bir *geri kenardır* ve tam bir döngüyü kapatır.
    Döngü sayısı grafın çevrimsel sayısına eşittir — bütün döngüleri
    saymak üstel maliyetlidir, temel döngüler ise hem yeterlidir hem ucuz.
    """
    ebeveyn: dict[str, str] = {}

    def bul(x: str) -> str:
        ebeveyn.setdefault(x, x)
        while ebeveyn[x] != x:
            ebeveyn[x] = ebeveyn[ebeveyn[x]]
            x = ebeveyn[x]
        return x

    komsu: dict[str, list[tuple[str, dict]]] = {}
    geri: list[dict] = []
    for j in joins:
        a, b = fold(j.get("left", "")), fold(j.get("right", ""))
        if not a or not b or a == b:
            continue
        ka, kb = bul(a), bul(b)
        if ka == kb:
            geri.append(j)
            continue
        ebeveyn[ka] = kb
        komsu.setdefault(a, []).append((b, j))
        komsu.setdefault(b, []).append((a, j))

    def yol(bas: str, son: str) -> list[dict]:
        """Ormandaki bas→son yolunun kenarları (genişlik öncelikli)."""
        onceki: dict[str, tuple[str, dict]] = {bas: ("", {})}
        kuyruk = [bas]
        while kuyruk:
            d = kuyruk.pop(0)
            if d == son:
                break
            for k, j in komsu.get(d, ()):
                if k not in onceki:
                    onceki[k] = (d, j)
                    kuyruk.append(k)
        if son not in onceki:
            return []
        kenarlar = []
        d = son
        while onceki[d][0]:
            d, j = onceki[d]
            kenarlar.append(j)
        return kenarlar

    donguler = []
    for j in geri:
        a, b = fold(j.get("left", "")), fold(j.get("right", ""))
        donguler.append([j] + yol(a, b))
    return donguler


def _dongu_cozulmus(dongu: list[dict], contexts: list[dict]) -> bool:
    """Döngü bir context tarafından çözülmüş mü?

    BO'da context, bir yıldız şemasının join yolunu ayırır. Bir döngü
    ancak **hiçbir context'in içine tümüyle sığmıyorsa** çözülmüş sayılır;
    tek bir context döngünün bütün join'lerini içeriyorsa o context içinde
    yol hâlâ belirsizdir.
    """
    if not contexts:
        return False
    kimlikler = {str(j.get("id", "")) for j in dongu if j.get("id") not in (None, "")}
    if not kimlikler:
        # Join'lerin kimliği yoksa context eşleşmesi kurulamaz; "çözülmüş"
        # demek uydurma olur — çözülmemiş sayıp kullanıcıya baktırıyoruz.
        return False
    icinde_duran = False
    for c in contexts:
        cj = {str(x) for x in (c.get("joins") or ())}
        if kimlikler <= cj:
            icinde_duran = True
    return not icinde_duran


def _bicim(ad: str) -> str:
    """Adın yazım biçimi — kural dışarıdan gelmez, veriden çıkarılır."""
    harf = [c for c in ad if c.isalpha()]
    if not harf:
        return "diğer"
    if all(c.isupper() for c in harf):
        return "TÜMÜ BÜYÜK"
    if all(c.islower() for c in harf):
        return "tümü küçük"
    # Her kelimenin ilk harfi büyük mü?
    kelimeler = [k for k in re.split(r"[\s_\-]+", ad) if k and k[0].isalpha()]
    if kelimeler and all(k[0].isupper() for k in kelimeler):
        return "Her Kelime Büyük"
    if kelimeler and kelimeler[0][0].isupper():
        return "İlk Kelime Büyük"
    return "diğer"


def _check_universe_ek(uni: UniverseInfo, out: list[Finding],
                       kullanilan_tablolar: set[str]) -> None:
    ad = uni.name
    nesneler = uni.objects or []
    joins = list(uni.joins or ())

    # --- Context'siz döngü: sorgu ÇALIŞIR ama sayı yanlış çıkar ---
    # Kısa döngü eyleme dönüşür ("şu üç tabloya bak"), 40 tablolık bir döngü
    # dönüşmez. Bu yüzden kısadan uzuna sıralanır ve liste sınırlanır —
    # ama sınırın DIŞINDA kalan sayısı ayrıca söylenir, saklanmaz.
    cozulmemis = sorted(
        (d for d in _dongu_bul(joins)
         if not _dongu_cozulmus(d, uni.contexts or [])), key=len)
    for dongu in cozulmemis[:DONGU_SINIRI]:
        tablolar = []
        for j in dongu:
            for uc in (j.get("left", ""), j.get("right", "")):
                if uc and uc not in tablolar:
                    tablolar.append(uc)
        out.append(Finding(
            K_JOIN_DONGU, YUKSEK, ad, " → ".join(tablolar),
            "Join döngüsü var, context'le ayrılmamış (%d join)" % len(dongu),
            "İki tablo arasında birden çok yol olduğunda sorgu hangi yolu "
            "seçtiğini söylemez: toplamlar sessizce şişer ya da satır kaybolur. "
            "IDT'de context tanımlayın ya da tabloyu alias'layın."))
    if len(cozulmemis) > DONGU_SINIRI:
        out.append(Finding(
            K_JOIN_DONGU_COK, YUKSEK, ad,
            "%d bağımsız döngü" % len(cozulmemis),
            "Çözülmemiş döngü sayısı %d — ilk %d tanesi (en kısalar) "
            "yukarıda listelendi" % (len(cozulmemis), DONGU_SINIRI),
            "Bu ölçekte tek tek düzeltmek yerine data foundation'ın context "
            "tasarımı baştan gözden geçirilmelidir."))

    # --- Join'siz ada tablo: kartezyen çarpım ---
    if len(uni.table_infos or ()) > 1:
        baglantili: set[str] = set()
        for j in joins:
            for uc in ("left", "right"):
                if j.get(uc):
                    baglantili.add(fold(j[uc]))
        for ti in uni.table_infos or ():
            tad = ti.get("name", "")
            if not tad:
                continue
            if fold(tad) in kullanilan_tablolar and fold(tad) not in baglantili:
                out.append(Finding(
                    K_TABLO_BAGLANTISIZ, YUKSEK, ad, tad,
                    "Tablo nesnelerde kullanılıyor ama hiçbir join'i yok",
                    "Bu tablodan bir nesne başka bir tablonun nesnesiyle aynı "
                    "sorguya girerse kartezyen çarpım oluşur — satır sayısı "
                    "çarpılır. Join tanımlayın."))

    # --- Toplaması olmayan ölçü ---
    for uo in nesneler:
        if fold(uo.get("kind", "")) != "measure":
            continue
        etiket = ((uo.get("folder", "") + "\\") if uo.get("folder") else "") \
            + uo.get("name", "")
        sql = (uo.get("select") or "").lower()
        if not sql:
            continue                       # SQL boşluğu ayrı bulgu olarak var
        if any(re.search(r"\b%s\s*\(" % f, sql) for f in _TOPLAMA):
            continue
        if (uo.get("projection") or "").strip().lower() not in ("", "none"):
            # Toplama SQL'de değil, projeksiyon işlevinde yapılıyor — geçerli
            continue
        out.append(Finding(
            K_OLCU_TOPLAMASIZ, YUKSEK, ad, etiket,
            "Ölçünün SQL'inde toplama işlevi ve projeksiyonu yok",
            "Ölçü toplanmazsa rapor ayrıntı satırlarını olduğu gibi gösterir; "
            "kullanıcı toplam sanır. SUM/COUNT ekleyin ya da projeksiyon "
            "işlevini tanımlayın."))

    # --- Aynı ad, farklı klasör ---
    ada_gore: dict[str, list[str]] = {}
    for uo in nesneler:
        n = uo.get("name", "")
        if n:
            ada_gore.setdefault(fold(n), []).append(uo.get("folder", "") or "(kök)")
    for anahtar, klasorler in ada_gore.items():
        if len(set(klasorler)) > 1:
            asil = next(uo.get("name", "") for uo in nesneler
                        if fold(uo.get("name", "")) == anahtar)
            out.append(Finding(
                K_NESNE_AYNI_AD, ORTA, ad, asil,
                "Aynı ad %d ayrı klasörde: %s" % (
                    len(set(klasorler)), ", ".join(sorted(set(klasorler)))),
                "Rapor yazan hangisini seçtiğini ad'dan anlayamaz; bu araç da "
                "eşleştirmeyi ancak klasörle kesinleştirebilir."))

    # --- Adlandırma: kural DIŞARIDAN gelmez, universe'ün kendisinden çıkar ---
    bicimler: dict[str, list[str]] = {}
    for uo in nesneler:
        n = uo.get("name", "")
        if n:
            bicimler.setdefault(_bicim(n), []).append(n)
    if bicimler:
        baskin, ornekler = max(bicimler.items(), key=lambda kv: len(kv[1]))
        toplam = sum(len(v) for v in bicimler.values())
        # Baskın biçim gerçekten baskın değilse ortada bir standart yoktur;
        # "aykırı" demek uydurma olur.
        if len(ornekler) >= 10 and len(ornekler) / toplam >= 0.8:
            for bicim, adlar in bicimler.items():
                if bicim == baskin:
                    continue
                out.append(Finding(
                    K_NESNE_ADLANDIRMA, DUSUK, ad,
                    ", ".join(sorted(adlar)[:8])
                    + (" …(+%d)" % (len(adlar) - 8) if len(adlar) > 8 else ""),
                    "%d nesne “%s”, universe'ün geri kalanı (%%%.0f) “%s”" % (
                        len(adlar), bicim, 100 * len(ornekler) / toplam, baskin),
                    "Bu bir varsayılan standart değil, bu universe'ün kendi "
                    "baskın yazımıdır; aykırı kalanlar göze çarpsın diye."))


# ---------------------------------------------------- PowerDesigner modeli
# Model, veri tabanının SÖZLEŞMESİDİR: doğru kardinaliteyi, gerçek kolon
# listesini ve tanımlı ilişkileri o bilir. Universe ile karşılaştırınca
# ikisinin ayrıştığı yerler çıkar.
K_MODEL_KOLON_YOK = "model.kolon_yok"
K_MODEL_KULLANILMIYOR = "model.bi_kullanmiyor"
K_MODEL_FK_JOIN_YOK = "model.fk_var_join_yok"
K_MODEL_JOIN_FK_YOK = "model.join_var_fk_yok"
K_MODEL_KARDINALITE = "model.kardinalite_celisik"


def _join_cifti(a: str, b: str) -> tuple[str, str]:
    """Yönden bağımsız karşılaştırma anahtarı."""
    x, y = fold(a), fold(b)
    return (x, y) if x <= y else (y, x)


def check_model(model, index, result=None) -> LintReport:
    """PowerDesigner modeli ile universe/lineage arasındaki tutarsızlıklar.

    `model`: `parser.pdm.DataModel` · `index`: `parser.lineage.LineageIndex`

    Model tarafı **yetkilidir**: kardinaliteyi ve gerçek kolon listesini o
    bilir. Bu yüzden çelişkilerde "model böyle diyor" bilgisi bulguya yazılır.
    """
    from . import pdm as _pdm

    rapor = LintReport(scope_label="model dosyası")
    rapor.checked = [ad for _yol, ad, _hedef in (model.sources or [])]

    eslesme = _pdm.match_columns(model, index.by_column.keys())
    if not eslesme.comparable:
        # Universe içeriği okunmamış — karşılaştıracak kolon yok. Bu durumda
        # "modelin hiçbir kolonu kullanılmıyor" demek yanlış alarmdır; tek
        # bulgu, ölçümün yapılamadığıdır.
        rapor.findings.append(Finding(
            K_MODEL_KULLANILMIYOR, DUSUK, "-", "-",
            "Model karşılaştırılamadı — universe içeriği okunmamış",
            "Universe'ler sayfasından “🔓 İçeriği Oku (CMS)” ile okuyun; "
            "kolon eşleşmesi ancak ondan sonra ölçülebilir."))
        return rapor

    # 1) Universe SQL'inde geçip modelde olmayan kolon — biri yanlış
    for anahtar in eslesme.missing_in_model:
        tablo, _, kolon = anahtar.partition(".")
        nesneler = index.by_column.get(anahtar) or []
        kim = ", ".join(sorted({u.name for u, _o in nesneler})[:3])
        rapor.findings.append(Finding(
            K_MODEL_KOLON_YOK, YUKSEK, kim or "-", "%s.%s" % (tablo.upper(), kolon.upper()),
            "Universe SQL'i bu kolona dayanıyor ama modelde yok",
            "Ya model eskimiş ya universe kırık. Sorgu çalışma anında patlayabilir."))

    # 2) Modelde olup BI'ın hiç kullanmadığı kolon — ölü şema adayı
    #    Tablo bazında toplanır; 2 500 kolonu tek tek listelemek okunmaz olur.
    olu_tablo: dict[str, int] = {}
    for anahtar in eslesme.unused_in_bi:
        olu_tablo[anahtar.split(".", 1)[0]] = olu_tablo.get(anahtar.split(".", 1)[0], 0) + 1
    for t in model.tables:
        k = fold(t.name)
        kullanilmayan = olu_tablo.get(k, 0)
        if kullanilmayan and kullanilmayan == len(t.columns):
            rapor.findings.append(Finding(
                K_MODEL_KULLANILMIYOR, ORTA, t.model or "-", t.name,
                "Tablonun hiçbir kolonu BI tarafında kullanılmıyor (%d kolon)"
                % len(t.columns),
                "Bu analizdeki universe'ler bu tabloya hiç dokunmuyor; "
                "kapsam dışı raporlar kullanıyor olabilir."))

    # 3/4/5) Model FK'leri ile universe join'lerini karşılaştır
    uni_joinler: dict[tuple[str, str], list] = {}
    for uni in (index.universes or {}).values():
        for j in uni.joins or ():
            sol, sag = j.get("left", ""), j.get("right", "")
            if sol and sag:
                uni_joinler.setdefault(_join_cifti(sol, sag), []).append((uni, j))

    model_fk: dict[tuple[str, str], list] = {}
    for r in model.references or ():
        if r.parent_table and r.child_table:
            model_fk.setdefault(_join_cifti(r.parent_table, r.child_table), []).append(r)

    # Universe'ün gerçekten dokunduğu tablolar (yoksa "eksik join" demek haksız)
    uni_tablolar = {fold(t.get("name", "")) for uni in (index.universes or {}).values()
                    for t in uni.table_infos or ()}

    for cift, fkler in model_fk.items():
        if cift in uni_joinler:
            continue
        if not (cift[0] in uni_tablolar and cift[1] in uni_tablolar):
            continue          # universe bu tablolarla ilgilenmiyor
        r = fkler[0]
        rapor.findings.append(Finding(
            K_MODEL_FK_JOIN_YOK, ORTA, r.model or "-",
            "%s ↔ %s" % (r.parent_table, r.child_table),
            "Modelde yabancı anahtar var, universe'te karşılık join yok",
            "Universe tasarımcısı ilişkiyi kaçırmış olabilir; "
            "kullanıcı iki tabloyu birlikte sorgulayamaz."))

    for cift, jlist in uni_joinler.items():
        uni, j = jlist[0]
        if cift not in model_fk:
            rapor.findings.append(Finding(
                K_MODEL_JOIN_FK_YOK, ORTA, uni.name,
                "%s ↔ %s" % (j.get("left", ""), j.get("right", "")),
                "Universe'te join var, modelde yabancı anahtar yok",
                "İlişki modelde tanımsız; kardinalite doğrulanamıyor."))
            continue
        # Kardinalite çelişkisi — modelin bildiği doğrudur
        uni_kard = (j.get("cardinality") or "").strip()
        model_kard = (model_fk[cift][0].cardinality or "").strip()
        if uni_kard and model_kard and not _kardinalite_uyumlu(uni_kard, model_kard):
            rapor.findings.append(Finding(
                K_MODEL_KARDINALITE, YUKSEK, uni.name,
                "%s ↔ %s" % (j.get("left", ""), j.get("right", "")),
                "Kardinalite çelişkili — universe: %s · model: %s"
                % (uni_kard, model_kard),
                "Yanlış kardinalite fan/chasm trap üretir; "
                "toplamlar sessizce şişebilir. Model yetkilidir."))

    sira = {YUKSEK: 0, ORTA: 1, DUSUK: 2}
    rapor.findings.sort(key=lambda f: (sira.get(f.severity, 9), f.code, f.universe, f.target))
    return rapor


def _kardinalite_uyumlu(uni: str, model: str) -> bool:
    """`1-N` (universe) ile `0..*` (PowerDesigner) aynı şeyi mi söylüyor?

    İki taraf farklı yazım kullanır; yalnız **çokluk** karşılaştırılır:
    modelde `*` varsa çoka-bir beklenir, yoksa bire-bir.
    """
    u, m = uni.lower(), model.lower()
    u_cok = "n" in u or "*" in u or "many" in u
    m_cok = "*" in m or "n" in m or "many" in m
    return u_cok == m_cok
