"""Komut satırı kipi — arayüzsüz çalıştırma ve zamanlama için.

Bugüne kadar her şey elle, arayüzden yapılıyordu. Bir BI ekibi bu denetimleri
gecelik iş olarak koşturmak ister; bu modül onu sağlar.

    python -m webi_inspector.cli analiz <yol> --rapor cikti.xlsx
    python -m webi_inspector.cli fark eski.wiproj yeni.wiproj
    python -m webi_inspector.cli ara <yol> "ürün kodu"
    python -m webi_inspector.cli denetim <yol>

**Çıkış kodları** (zamanlanmış işlerde kapı olarak kullanılır):

===  ==========================================================
0    Sorun yok
1    Çalıştırma hatası (dosya yok, okunamadı…)
2    Bulgu var — `fark`'ta var olan raporu etkileyen değişiklik,
     `denetim`'de yüksek önemli bulgu
===  ==========================================================

Tk **yüklenmez**: yalnız `parser` ve `reporting` kullanılır, böylece grafik
arayüzü olmayan sunucularda da çalışır.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

# Türkçe çıktı, cp1252 konsollarda da bozulmasın.
#
# ÖNEMLİ: `sys.stdout = io.TextIOWrapper(sys.stdout.buffer, ...)` YAPILMAZ.
# O biçim ESKİ sarmalayıcı nesnesini düşürür; nesne çöp toplanırken altındaki
# ham tamponu KAPATIR ve o tampon yeni sarmalayıcıyla paylaşılıyordu. Sonuç:
# bu modülü import eden başka bir program (testler, bir GUI, bir betik) bir
# süre sonra "I/O operation on closed file" alır. Birim testlerinde tam olarak
# bu oldu (15.12.2026). `reconfigure` yeni nesne yaratmaz, aynı akışı yerinde
# ayarlar — import yan etkisi bırakmaz.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):            # tampon yoksa ya da kapalıysa
    pass

from .parser import analyze_path, diff as _diff, lineage as L, lint as _lint, search as _search
from .parser.lcm_options import ContentOptions, PRINCIPAL_MODES
from .parser.serialize import dict_to_result, result_to_dict
from .reporting import export_lineage_report

HATA, BULGU = 1, 2


def _yukle(yol: str):
    """`.wiproj`/`.wiuni` ise JSON olarak, değilse arşiv/dosya olarak okur."""
    if yol.lower().endswith((".wiproj", ".wiuni", ".json")):
        with open(yol, encoding="utf-8") as fh:
            return dict_to_result(json.load(fh))
    return analyze_path(yol)


def _yaz(metin: str, sessiz: bool = False) -> None:
    if not sessiz:
        print(metin)


# ------------------------------------------------------------------ analiz
def cmd_analiz(a) -> int:
    res = _yukle(a.yol)
    ix = L.build_index(res)
    s = ix.stats
    _yaz("Kaynak       : %s" % a.yol, a.sessiz)
    _yaz("Rapor        : %d" % len(res.reports), a.sessiz)
    _yaz("Nesne        : %d" % len(res.all_objects), a.sessiz)
    _yaz("Universe     : %d (%d içeriği okunmuş)" % (
        len(res.universe_defs),
        sum(1 for u in res.universe_defs if u.objects)), a.sessiz)
    _yaz("Eşleşme      : %d kesin · %d olası · %d eşleşmedi (%%%.0f)" % (
        s["kesin"], s["olası"], s["yok"], 100 * s["oran"]), a.sessiz)
    _yaz("Kolon indeksi: %d kolon · %d tablo" % (
        len(ix.by_column), len(ix.by_table)), a.sessiz)
    olu = ix.unused_objects()
    cekilip = ix.unused_in_report()
    _yaz("Ölü nesne    : %d universe nesnesi · %d çekilip kullanılmayan" % (
        len(olu), len(cekilip)), a.sessiz)
    if ix.unparsed:
        _yaz("UYARI        : %d nesnenin SQL'i çözülemedi — kolon düzeyi liste eksik"
             % len(ix.unparsed), a.sessiz)

    if a.rapor:
        export_lineage_report(ix, a.rapor, _lint.check(res, ix))
        _yaz("Rapor yazıldı: %s" % a.rapor, a.sessiz)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(result_to_dict(res), fh, ensure_ascii=False, indent=1)
        _yaz("JSON yazıldı : %s" % a.json, a.sessiz)
    return 0


# ------------------------------------------------------------------ depo
def _depo(a):
    from . import store
    return store.open_store(a.depo)


def cmd_kaydet(a) -> int:
    """Analizi ortak depoya tarihli bir anlık görüntü olarak yazar."""
    from . import store
    res = _yukle(a.yol)
    ix = L.build_index(res)
    lr = _lint.check(res, ix)
    conn = _depo(a)
    try:
        sid = store.save_snapshot(conn, res, ix, lr, label=a.etiket or "")
    finally:
        conn.close()
    _yaz("Anlık görüntü #%d yazıldı: %s" % (sid, a.depo), a.sessiz)
    _yaz("  %d rapor · %d nesne · eşleşme %d kesin / %d eşleşmedi" % (
        len(res.reports), len(res.all_objects),
        ix.stats["kesin"], ix.stats["yok"]), a.sessiz)
    return 0


def cmd_gecmis(a) -> int:
    from . import store
    conn = _depo(a)
    try:
        kayitlar = store.trend(conn, a.sinir) if a.trend else store.list_snapshots(conn, a.sinir)
    finally:
        conn.close()
    if not kayitlar:
        _yaz("Depo boş.", a.sessiz)
        return 0
    _yaz("%-4s %-20s %-16s %7s %8s %9s %s" % (
        "no", "tarih", "etiket", "rapor", "nesne", "eşleşmez", "kaynak"), a.sessiz)
    for k in (reversed(kayitlar) if a.trend else kayitlar):
        fark = ""
        if a.trend and "d_n_objects" in k:
            fark = "  (nesne %+d · eşleşmeyen %+d)" % (k["d_n_objects"], k["d_match_none"])
        _yaz("%-4d %-20s %-16s %7d %8d %9d %s%s" % (
            k["id"], k["taken_at"][:19], (k["label"] or "-")[:16], k["n_reports"],
            k["n_objects"], k["match_none"], (k["source"] or "")[-40:], fark), a.sessiz)
    return 0


def cmd_sorgu(a) -> int:
    """Depoda ham SQL çalıştırır (yalnız okuma)."""
    from . import store
    if not a.sql.lstrip().lower().startswith(("select", "with")):
        print("HATA: yalnız SELECT/WITH sorgusu çalıştırılır", file=sys.stderr)
        return HATA
    conn = store.open_store(a.depo)
    try:
        cur = conn.execute(a.sql)
        basliklar = [d[0] for d in cur.description]
        satirlar = cur.fetchall()
    finally:
        conn.close()
    _yaz(" | ".join(basliklar), a.sessiz)
    for r in satirlar[:a.sinir]:
        _yaz(" | ".join("" if v is None else str(v) for v in r), a.sessiz)
    if len(satirlar) > a.sinir:
        _yaz("… %d satır daha" % (len(satirlar) - a.sinir), a.sessiz)
    return 0


# ------------------------------------------------------------------- fark
def cmd_fark(a) -> int:
    if a.depo:
        from . import store
        conn = store.open_store(a.depo)
        try:
            eski = store.load_snapshot(conn, store.resolve_snapshot(conn, a.eski))
            yeni = store.load_snapshot(conn, store.resolve_snapshot(conn, a.yeni))
        finally:
            conn.close()
        return _fark_yaz(a, eski, yeni)
    eski, yeni = _yukle(a.eski), _yukle(a.yeni)
    return _fark_yaz(a, eski, yeni)


def _fark_yaz(a, eski, yeni) -> int:
    rapor = _diff.compare(eski, yeni)
    _yaz(rapor.summary(), a.sessiz)
    riskli = rapor.risky()
    if riskli:
        _yaz("", a.sessiz)
        _yaz("VAR OLAN RAPORLARI ETKİLEYEN DEĞİŞİKLİKLER:", a.sessiz)
        for c in riskli:
            _yaz("  [%s] %s ▸ %s — %s" % (c.action, c.universe, c.target, c.detail),
                 a.sessiz)
            _yaz("       etkilenen: %s" % ", ".join(c.affected), a.sessiz)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump([{
                "tur": c.kind, "eylem": c.action, "universe": c.universe,
                "hedef": c.target, "ayrinti": c.detail, "etkilenen": c.affected,
                "riskli": c.risky,
            } for c in rapor.changes], fh, ensure_ascii=False, indent=1)
        _yaz("JSON yazıldı: %s" % a.json, a.sessiz)
    return BULGU if riskli else 0


# ----------------------------------------------------------------- model
def cmd_model(a) -> int:
    """PowerDesigner modelini analizle karşılaştırır.

    Çıkış kodu 2 = model ile universe arasında yüksek önemli tutarsızlık var
    (kolon modelde yok, kardinalite çelişkili). Zamanlanmış işte kapı olur.
    """
    from .parser import pdm as _pdm
    model = _pdm.parse_path(a.model)
    _yaz(model.summary(), a.sessiz)
    for yol, sebep in model.errors[:5]:
        _yaz("  UYARI %s — %s" % (os.path.basename(yol), sebep), a.sessiz)
    if not model.tables:
        print("HATA: okunabilir .pdm bulunamadı", file=sys.stderr)
        return HATA

    res = _yukle(a.yol)
    ix = L.build_index(res)
    es = _pdm.match_columns(model, ix.by_column.keys())
    _yaz("", a.sessiz)
    _yaz(es.summary(), a.sessiz)

    rapor = _lint.check_model(model, ix, res)
    _yaz("", a.sessiz)
    _yaz(rapor.summary(), a.sessiz)
    for f in rapor.findings:
        if a.yalniz_yuksek and f.severity != _lint.YUKSEK:
            continue
        _yaz("  [%-6s] %s ▸ %s — %s" % (f.severity, f.universe, f.target, f.message),
             a.sessiz)

    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump({
                "model": {"tablo": len(model.tables), "kolon": model.column_count,
                          "fk": len(model.references)},
                "kapsam": {"eslesen": es.matched,
                           "modelde_yok": es.missing_in_model,
                           "bi_kullanmiyor": es.unused_in_bi[:2000]},
                "bulgular": [{"kod": f.code, "onem": f.severity, "kaynak": f.universe,
                              "hedef": f.target, "mesaj": f.message}
                             for f in rapor.findings],
            }, fh, ensure_ascii=False, indent=1)
        _yaz("JSON yazıldı: %s" % a.json, a.sessiz)
    return BULGU if rapor.by_severity(_lint.YUKSEK) else 0


# ---------------------------------------------------------------- denetim
def cmd_denetim(a) -> int:
    res = _yukle(a.yol)
    ix = L.build_index(res)
    rapor = _lint.check(res, ix)
    _yaz(rapor.summary(), a.sessiz)
    for f in rapor.findings:
        if a.yalniz_yuksek and f.severity != _lint.YUKSEK:
            continue
        _yaz("  [%-6s] %s ▸ %s — %s" % (f.severity, f.universe, f.target, f.message),
             a.sessiz)
    if a.rapor:
        export_lineage_report(ix, a.rapor, rapor)
        _yaz("Rapor yazıldı: %s" % a.rapor, a.sessiz)
    return BULGU if rapor.by_severity(_lint.YUKSEK) else 0


# ------------------------------------------------------------------- ara
def cmd_model_kaydet(a) -> int:
    """PowerDesigner modelini ortak depoya tarihli anlık görüntü olarak yazar."""
    from . import store
    from .parser import pdm as _pdm
    model = _pdm.parse_path(a.model)
    if not model.tables:
        print("HATA: okunabilir .pdm bulunamadı", file=sys.stderr)
        return HATA
    conn = _depo(a)
    try:
        mid = store.save_model_snapshot(conn, model, source=a.model,
                                        label=a.etiket or "")
    finally:
        conn.close()
    _yaz("Model anlık görüntüsü #%d yazıldı: %s" % (mid, a.depo), a.sessiz)
    _yaz("  " + model.summary(), a.sessiz)
    return 0


def cmd_model_fark(a) -> int:
    """İki model sürümünü karşılaştırır — ve hangi raporu ilgilendirdiğini söyler.

    Çıkış kodu 2 = var olan bir raporu kırabilecek değişiklik var.
    """
    from . import store
    from .parser import diff as _diff
    from .parser import pdm as _pdm

    def _model_al(ref: str, conn):
        """Ref bir dosya/klasör yoluysa oradan, değilse depodan okur."""
        if os.path.exists(ref):
            return _pdm.parse_path(ref), ref
        if conn is None:
            raise FileNotFoundError(
                "%s bir yol değil; depodan okumak için --depo verin" % ref)
        mid = store.resolve_model_snapshot(conn, ref)
        return store.load_model_snapshot(conn, mid), "depo #%d" % mid

    conn = _depo(a) if a.depo else None
    try:
        eski, eski_ad = _model_al(a.eski, conn)
        yeni, yeni_ad = _model_al(a.yeni, conn)
    finally:
        if conn is not None and not a.yol:
            conn.close()
            conn = None

    ix = None
    if a.yol:
        # Etki ancak bir analiz varsa doldurulabilir: hangi rapor kırılır?
        ix = L.build_index(_yukle(a.yol))
    try:
        rapor = _diff.compare_models(eski, yeni, ix)
    finally:
        if conn is not None:
            conn.close()

    _yaz("%s  →  %s" % (eski_ad, yeni_ad), a.sessiz)
    _yaz(rapor.summary(), a.sessiz)
    if ix is None and rapor.changes:
        # Değişiklik yokken bu notu yazmak gereksiz gürültü; değişiklik VARKEN
        # yazmamak ise yanlış rahatlık verir.
        _yaz("  NOT: analiz kaynağı verilmedi (--analiz) — etkilenen raporlar "
             "listelenmedi. Bu 'hiçbir rapor etkilenmiyor' demek DEĞİLDİR.",
             a.sessiz)
    _yaz("", a.sessiz)
    for c in rapor.changes:
        if a.yalniz_riskli and not c.risky:
            continue
        isaret = {"eklendi": "+", "silindi": "-"}.get(c.action, "~")
        _yaz("%s %-16s %-46s %s%s" % (
            isaret, c.kind, c.target[:46], c.detail[:64],
            ("   → " + ", ".join(c.affected[:4])) if c.affected else ""), a.sessiz)

    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump({
                "eski": eski_ad, "yeni": yeni_ad,
                "etki_olculebildi": rapor.impact_measurable,
                "ozet": rapor.summary(),
                "degisiklikler": [
                    {"tur": c.kind, "islem": c.action, "kapsam": c.universe,
                     "hedef": c.target, "detay": c.detail,
                     "etkilenen": c.affected, "riskli": c.risky}
                    for c in rapor.changes],
            }, fh, ensure_ascii=False, indent=1)
        _yaz("JSON yazıldı: %s" % a.json, a.sessiz)
    return BULGU if rapor.risky() else 0


def cmd_sozluk(a) -> int:
    """Devir teslim veri sözlüğünü Word belgesi olarak yazar."""
    from . import reporting
    res = _yukle(a.yol)
    ix = L.build_index(res)
    lr = _lint.check(res, ix)
    model = None
    if a.model:
        from .parser import pdm as _pdm
        model = _pdm.parse_path(a.model)
        if not model.tables:
            print("HATA: okunabilir .pdm bulunamadı: %s" % a.model, file=sys.stderr)
            return HATA
    reporting.export_data_dictionary(ix, a.cikti, model=model, result=res,
                                     lint_report=lr)
    _yaz("Veri sözlüğü yazıldı: %s" % a.cikti, a.sessiz)
    _yaz("  %d rapor · %d eşleşme · %d kolon zinciri" % (
        len(res.reports), len(ix.matches), len(ix.by_column)), a.sessiz)
    if not ix.by_column:
        _yaz("  NOT: universe içeriği okunmamış — kolon sözlüğü bölümü boştur.",
             a.sessiz)
    if model is not None:
        at, tt, ak, tk = reporting._aciklama_kapsami(model)
        _yaz("  model açıklaması: %d/%d tablo · %d/%d kolon" % (at, tt, ak, tk),
             a.sessiz)
    return 0


def cmd_goc(a) -> int:
    """Power BI / Tableau göç envanteri.

    Çıkış kodu her zaman 0: bu bir denetim değil, bir kapsam ölçümüdür.
    """
    from . import reporting
    from .parser import migrate as _migrate
    res = _yukle(a.yol)
    ix = L.build_index(res)
    env = _migrate.build(res, ix)

    _yaz(env.summary(), a.sessiz)
    _yaz("", a.sessiz)
    _yaz("SINIRLAR — bu envanterin ölçemedikleri:", a.sessiz)
    for c in env.caveats:
        _yaz("  · " + c, a.sessiz)

    if not a.sessiz:
        _yaz("", a.sessiz)
        _yaz("EN ÇOK PAYLAŞILAN NESNELER (göçte önce bunlar taşınır):", a.sessiz)
        for s in env.shared[:15]:
            if not s.shared:
                break
            _yaz("  %3d rapor  %s ▸ %s%s" % (
                len(s.reports), s.universe,
                (s.folder + "\\") if s.folder else "", s.name), a.sessiz)
        _yaz("", a.sessiz)
        _yaz("EN YÜKSEK TAŞIMA YÜKÜ:", a.sessiz)
        for r in sorted(env.reports, key=lambda x: -(x.queries * 2 + x.variables
                                                     + x.tabs))[:10]:
            _yaz("  [%-6s] %-44s %d sorgu · %d değişken · %d sekme" % (
                r.effort, r.name[:44], r.queries, r.variables, r.tabs), a.sessiz)

    if a.rapor:
        reporting.export_migration(env, a.rapor)
        _yaz("", a.sessiz)
        _yaz("Envanter yazıldı: %s" % a.rapor, a.sessiz)
    return 0


def cmd_ara(a) -> int:
    res = _yukle(a.yol)
    sonuc = _search.search(res, a.terim, limit=a.sinir)
    _yaz(sonuc.summary(), a.sessiz)
    for tur, vurus in sonuc.by_kind().items():
        _yaz("", a.sessiz)
        _yaz("%s (%d)" % (tur, len(vurus)), a.sessiz)
        for h in vurus[:a.sinir]:
            _yaz("   %-44s %s" % (h.label[:44], h.context[:60]), a.sessiz)
    return 0 if sonuc.hits else 0


def _haric_yollar(a, agac) -> list:
    """`--haric` ve `--kisiselsiz` bayraklarindan dislanacak klasor yollari.

    getattr: bu isleyici programla da cagriliyor (testler, arayuz); yeni
    bayraklar eski cagrilari kirmasin.
    """
    haric = [x.strip() for x in (getattr(a, "haric", "") or "").split(",")
             if x.strip()]
    if getattr(a, "kisiselsiz", False):
        # Kisisel klasorler icerik kuralina takilip plana giriyor (icinde
        # gercek Webi var). ~WebIntelligence bunlarin en siki ornegi: WebI'nin
        # kendi kendine sakladigi taslak/kurtarma kopyalari.
        haric += [f.path for f in agac.folders
                  if f.path.startswith("User Folders/")
                  or f.folder_kind == "FavoritesFolder"
                  or f.path.split("/")[-1] == "~WebIntelligence"]
    return haric


def cmd_cms_goc(a) -> int:
    """CMS'ten klasör başına LCMBIAR üretir (ortam → ortam göçü).

    Uzun süren bir göç için konsol, arayüzden daha uygundur: oturum kapanmaz,
    çıktı dosyaya yönlendirilebilir, kesilirse aynı komut kaldığı yerden
    devam eder.
    """
    import getpass
    from .parser import cms_migrate as mig

    parola = a.parola or os.environ.get("CMS_PAROLA") or ""
    if not parola:
        # Parolayı komut satırına YAZMAYIN: işlem listesinde ve kabuk
        # geçmişinde görünür. Boş bırakılırsa buradan gizlice sorulur.
        parola = getpass.getpass("CMS parolasi: ")

    def log(m):
        print(m, flush=True)

    # "DEGISENLERI TASI" kipi: esik agac okunmadan ONCE cozulur ki gecersiz
    # tarih dakikalar suren taramadan sonra degil, hemen soylensin.
    hedef_cms = getattr(a, "hedef_cms", "") or ""
    try:
        esik_ms = mig.fark_esigi(getattr(a, "degisenler", ""), a.cikti,
                                 a.cms, hedef_cms)
    except ValueError as e:
        print("HATA: --degisenler tarihi cozulemedi. %s" % e, file=sys.stderr)
        return HATA

    t0 = time.time()
    baslangic_ms = int(t0 * 1000)
    log("Klasor agaci okunuyor...")
    agac = mig.read_tree(a.cms, a.kullanici, parola, a.kimlik, log=log)
    if not agac.ok:
        print("HATA: %s" % agac.message, file=sys.stderr)
        return HATA
    log("--- " + agac.message)

    secim = mig.fark_uygula(agac, esik_ms, log)
    if not secim.ok:
        print("HATA: %s" % secim.message, file=sys.stderr)
        return HATA
    if secim.bos:
        mig.fark_bos_kosu(a.cikti, a.cms, hedef_cms, baslangic_ms,
                          kaydet=not a.yalniz_plan)
        return 0

    haric = _haric_yollar(a, agac)
    paketler = mig.plan_packages(
        secim.folders, skeleton=not a.iskeletsiz,
        max_per_package=(a.parca or 10 ** 9),
        include_schedules=not a.zamanlamasiz,
        root=a.kok, skip_system=not a.sistemi_de_al,
        family_only=not getattr(a, "tum_agac", False),
        folders_only=getattr(a, "yalniz_klasorler", False),
        orphans=secim.orphans, exclude_paths=haric or None,
        skeleton_ids=secim.iskelet_idleri, app_ids=secim.evren_idleri)
    mig.fark_plani_isle(secim, paketler, log, _icerik_coz(a))
    if haric:
        log("(%d klasor haric tutuldu)" % len(set(haric)))
    # "koksuz" da gercek bir pakettir: tum icerik orada olabilir.
    icerik = [p for p in paketler if p.kind in mig.ICERIK_TURLERI]
    durum = mig.fark_plan_durumu(paketler, secim)
    if durum == "kapsam_disi":
        # Tasinacak is yok ama kosu basarili: kayit ilerler, yoksa ayni
        # kapsam disi degisiklikler her kosuda yeniden listelenir.
        log("Degisenlerin hicbiri secilen kapsamda degil; tasinacak bir sey "
            "yok.")
        mig.fark_bos_kosu(a.cikti, a.cms, hedef_cms, baslangic_ms,
                          kaydet=not a.yalniz_plan)
        return 0
    if durum == "yok":
        print("HATA: paketlenecek icerik bulunamadi.", file=sys.stderr)
        return HATA
    # "atlanan" ve "koksuz_bilgi" dosya uretmeyen bilgi satirlaridir; dosya
    # listesinde bos satir olarak gorunmesinler.
    dosyali = [p for p in paketler if p.filename]
    log("%d paket planlandi, %d nesne:" % (len(dosyali),
                                           sum(p.expected for p in icerik)))
    for p in dosyali:
        log("   %-38s %s" % (p.filename, p.label))
    for p in paketler:
        if p.filename or not p.note:
            continue
        # "atlanan" notu satir basina bir klasor tutar ("yol\tsebep\tturler");
        # tek satira basilirsa okunmaz bir duvar oluyor.
        for satir in p.note.split("\n"):
            parca = satir.split("\t")
            if len(parca) == 3:
                log("   (atlandi) %-44s %s" % (parca[0], parca[2]))
            else:
                log("   (!) " + satir)
    if a.yalniz_plan:
        log("(--yalniz-plan verildi: export yapilmadi)")
        return 0

    kayit_klasoru = mig.fark_kayit_klasoru(a.cikti, secim, baslangic_ms, log)

    if getattr(a, "hedef_cms", ""):
        if not getattr(a, "hedef_kullanici", ""):
            print("HATA: --hedef-cms ile --hedef-kullanici de gerekir.",
                  file=sys.stderr)
            return HATA
        hp = (getattr(a, "hedef_parola", "")
              or os.environ.get("HEDEF_PAROLA") or "")
        if not hp:
            hp = getpass.getpass("HEDEF CMS parolasi: ")
        log("DOGRUDAN GOC: %s -> %s  (yerele dosya yazilmayacak)"
            % (a.cms, a.hedef_cms))
        res = mig.run_direct(
            (a.cms, a.kullanici, parola, a.kimlik),
            (a.hedef_cms, a.hedef_kullanici, hp,
             getattr(a, "hedef_kimlik", "secEnterprise")),
            kayit_klasoru, paketler,
            overwrite=not getattr(a, "ustune_yazma", False),
            allow_same=getattr(a, "ayni_sisteme_izin", False),
            partial_ok=not getattr(a, "kismi_dur", False),
            options=_icerik_coz(a),
            folder_paths={f.folder_id: f.path for f in agac.folders},
            resume=True, log=log)
    else:
        res = mig.run_export(a.cms, a.kullanici, parola, a.kimlik,
                             kayit_klasoru, paketler, resume=True,
                             options=_icerik_coz(a), log=log)
    mig.fark_kapanisi(a.cikti, a.cms, hedef_cms, baslangic_ms, res, secim,
                      log=log)
    log("--- " + res.message + "  (%.0f sn)" % (time.time() - t0))
    if res.report_path:
        log("Rapor: " + res.report_path)
    return 0 if res.ok else HATA


def _icerik_secenekleri(parser) -> None:
    """Pakete NE konacagini secen bayraklar — her biri AYRI (17.12.2026).

    Degerler sunucuya `lcm_cli.bat -help` ile soruldu, ezberden yazilmadi.
    Hepsinin varsayilani eski davranisla ayni.
    """
    g = parser.add_argument_group(
        "icerik ve yetkiler",
        "Pakete neyin girecegini tek tek secersiniz. Varsayilan: hepsi dahil.")
    g.add_argument("--bagimliliksiz", action="store_true", dest="bagimliliksiz",
                   help="universe/baglanti/zamanlanmis ornek EKLEME "
                        "(exportDependencies=false)")
    g.add_argument("--yetkisiz", action="store_true", dest="yetkisiz",
                   help="nesne duzeyi yetkileri EKLEME (includeSecurity=false)")
    g.add_argument("--uygulama-yetkisiz", action="store_true",
                   dest="uygulama_yetkisiz",
                   help="uygulama (CMC/BI launch pad) yetkilerini EKLEME")
    g.add_argument("--ust-duzey-yetkisiz", action="store_true",
                   dest="ust_duzey_yetkisiz",
                   help="ust duzey (kok) yetkileri EKLEME")
    g.add_argument("--yorumsuz", action="store_true", dest="yorumsuz",
                   help="rapor yorumlarini EKLEME (includeComments=false)")
    g.add_argument("--kullanicilar", default="all", dest="kullanicilar",
                   choices=list(PRINCIPAL_MODES),
                   help="yetkide adi gecen kullanicilar: all | none | "
                        "excludeTP (AD/LDAP haric) | onlyTP (yalniz AD/LDAP)")
    g.add_argument("--gruplar", default="all", dest="gruplar",
                   choices=list(PRINCIPAL_MODES),
                   help="yetkide adi gecen gruplar: all | none | excludeTP | onlyTP")
    g.add_argument("--federation-iliskileri", action="store_true",
                   dest="federation_iliskileri",
                   help="data federation is iliskilerini de ekle")
    g.add_argument("--grup-bi-tercihi", action="store_true",
                   dest="grup_bi_tercihi",
                   help="hedefteki grup BI tercihlerinin uzerine yaz")


def _icerik_coz(a) -> ContentOptions:
    """Ayristirilmis bayraklari ContentOptions'a cevirir."""
    return ContentOptions(
        dependencies=not getattr(a, "bagimliliksiz", False),
        security=not getattr(a, "yetkisiz", False),
        app_security=not getattr(a, "uygulama_yetkisiz", False),
        top_security=not getattr(a, "ust_duzey_yetkisiz", False),
        comments=not getattr(a, "yorumsuz", False),
        users=getattr(a, "kullanicilar", "all"),
        groups=getattr(a, "gruplar", "all"),
        federation=getattr(a, "federation_iliskileri", False),
        group_bi_prefs=getattr(a, "grup_bi_tercihi", False),
    )


def cmd_cms_geri(a) -> int:
    """Göç paketlerini hedef CMS'e sırayla yükler.

    `cms-goc`un tersi. Sıra bu komutun en önemli işi: `00_iskelet` önce
    gider (klasör ağacı + yetkiler), içerik sonra onun altına oturur.
    """
    import getpass
    from .parser import cms_restore as geri

    parola = a.parola or os.environ.get("CMS_PAROLA") or ""
    if not parola:
        # Parolayı komut satırına YAZMAYIN: işlem listesinde ve kabuk
        # geçmişinde görünür. Boş bırakılırsa buradan gizlice sorulur.
        parola = getpass.getpass("HEDEF CMS parolasi: ")

    def log(m):
        print(m, flush=True)

    paketler = geri.scan_packages(a.paketler)
    if not paketler:
        print("HATA: '%s' icinde .lcmbiar dosyasi yok." % a.paketler,
              file=sys.stderr)
        return HATA

    toplam = sum(p.size for p in paketler)
    log("%d paket bulundu, %.1f MB. Yukleme sirasi:"
        % (len(paketler), toplam / 1048576))
    for p in paketler:
        log("   %-38s %s%s" % (p.filename, p.label,
                               "   [ISKELET]" if p.is_skeleton else ""))
    if not any(p.is_skeleton for p in paketler):
        log("(!) Iskelet paketi (00_iskelet...) YOK. Klasorler icerik "
            "paketlerinden turetilecek; hedefte ayni adla elle acilmis "
            "klasor varsa agac ikiye bolunebilir.")
    if a.yalniz_plan:
        log("(--yalniz-plan verildi: yukleme yapilmadi)")
        return 0

    t0 = time.time()
    res = geri.run_import(a.cms, a.kullanici, parola, a.kimlik, a.paketler,
                          paketler, resume=not a.bastan,
                          overwrite=not a.ustune_yazma,
                          partial_ok=not getattr(a, "kismi_dur", False),
                          options=_icerik_coz(a),
                          log=log)
    log("--- " + res.message + "  (%.0f sn)" % (time.time() - t0))
    if res.report_path:
        log("Rapor: " + res.report_path)
    return 0 if res.ok else HATA


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="webi_inspector.cli",
        description="BI-Inspector — komut satırı kipi (arayüz gerekmez)")
    p.add_argument("--sessiz", action="store_true", help="ekrana yazma, yalnız çıkış kodu")
    alt = p.add_subparsers(dest="komut", required=True)

    a1 = alt.add_parser("analiz", help="dosya/klasör/proje çözümle ve özet ver")
    a1.add_argument("yol")
    a1.add_argument("--rapor", metavar="XLSX", help="tam lineage+denetim raporu yaz")
    a1.add_argument("--json", metavar="JSON", help="analiz sonucunu JSON olarak yaz")
    a1.set_defaults(func=cmd_analiz)

    a2 = alt.add_parser("fark", help="iki analizi karşılaştır (çıkış 2 = riskli değişiklik)")
    a2.add_argument("eski")
    a2.add_argument("yeni")
    a2.add_argument("--depo", metavar="DB",
                    help="dosya yolu yerine depodaki anlık görüntüler "
                         "(numara, son, sondan-1 ya da etiket)")
    a2.add_argument("--json", metavar="JSON", help="farkları JSON olarak yaz")
    a2.set_defaults(func=cmd_fark)

    a3 = alt.add_parser("denetim", help="universe kalite denetimi (çıkış 2 = yüksek bulgu)")
    a3.add_argument("yol")
    a3.add_argument("--yalniz-yuksek", dest="yalniz_yuksek", action="store_true")
    a3.add_argument("--rapor", metavar="XLSX")
    a3.set_defaults(func=cmd_denetim)

    a5 = alt.add_parser("kaydet", help="analizi ortak depoya tarihli olarak yaz")
    a5.add_argument("yol")
    a5.add_argument("--depo", metavar="DB", required=True)
    a5.add_argument("--etiket", metavar="AD", default="", help="ör. PROD-2026-08")
    a5.set_defaults(func=cmd_kaydet)

    a6 = alt.add_parser("gecmis", help="depodaki anlık görüntüler")
    a6.add_argument("--depo", metavar="DB", required=True)
    a6.add_argument("--sinir", type=int, default=30)
    a6.add_argument("--trend", action="store_true",
                    help="bir öncekine göre değişimi de göster")
    a6.set_defaults(func=cmd_gecmis)

    a7 = alt.add_parser("sorgu", help="depoda ham SQL çalıştır (yalnız SELECT)")
    a7.add_argument("--depo", metavar="DB", required=True)
    a7.add_argument("sql")
    a7.add_argument("--sinir", type=int, default=50)
    a7.set_defaults(func=cmd_sorgu)

    a8 = alt.add_parser(
        "model",
        help="PowerDesigner modeliyle karşılaştır (çıkış 2 = yüksek tutarsızlık)")
    a8.add_argument("yol", help="analiz kaynağı (.wid/.lcmbiar/klasör/.wiproj)")
    a8.add_argument("--model", metavar="PDM", required=True,
                    help=".pdm dosyası ya da .pdm'leri içeren klasör")
    a8.add_argument("--yalniz-yuksek", dest="yalniz_yuksek", action="store_true")
    a8.add_argument("--json", metavar="JSON")
    a8.set_defaults(func=cmd_model)

    a9 = alt.add_parser("model-kaydet",
                        help="PowerDesigner modelini depoya tarihli olarak yaz")
    a9.add_argument("model", help=".pdm dosyası ya da klasörü")
    a9.add_argument("--depo", metavar="DB", required=True)
    a9.add_argument("--etiket", metavar="AD", default="", help="ör. DWH-2026-08")
    a9.set_defaults(func=cmd_model_kaydet)

    a10 = alt.add_parser(
        "model-fark",
        help="iki model sürümünü karşılaştır (çıkış 2 = raporu kırabilir)")
    a10.add_argument("eski", help=".pdm yolu ya da depo referansı (3 / son / etiket)")
    a10.add_argument("yeni", help=".pdm yolu ya da depo referansı")
    a10.add_argument("--depo", metavar="DB", default="",
                     help="referanslar depodan çözülecekse")
    a10.add_argument("--analiz", dest="yol", metavar="KAYNAK", default="",
                     help="etkilenen raporları doldurmak için analiz kaynağı")
    a10.add_argument("--yalniz-riskli", dest="yalniz_riskli", action="store_true")
    a10.add_argument("--json", metavar="JSON")
    a10.set_defaults(func=cmd_model_fark)

    a11 = alt.add_parser("sozluk", help="devir teslim veri sozlugu (Word)")
    a11.add_argument("yol", help="analiz kaynagi")
    a11.add_argument("cikti", help="yazilacak .docx dosyasi")
    a11.add_argument("--model", metavar="PDM", default="",
                     help="is aciklamalarini modelden kat")
    a11.set_defaults(func=cmd_sozluk)

    a12 = alt.add_parser("goc", help="Power BI / Tableau goc envanteri")
    a12.add_argument("yol", help="analiz kaynagi")
    a12.add_argument("--rapor", metavar="XLSX", help="envanteri Excel'e yaz")
    a12.set_defaults(func=cmd_goc)

    a13 = alt.add_parser("cms-goc",
                         help="CMS'ten klasor basina LCMBIAR (ortam gocu)")
    a13.add_argument("--cms", required=True, metavar="SUNUCU:6400")
    a13.add_argument("--kullanici", required=True)
    a13.add_argument("--parola", default="",
                     help="bos birakin: gizlice sorulur (CMS_PAROLA da olur)")
    a13.add_argument("--kimlik", default="secEnterprise",
                     help="secEnterprise | secWinAD | secLDAP | secSAPR3")
    a13.add_argument("--cikti", required=True, metavar="KLASOR",
                     help="lcmbiar dosyalarinin yazilacagi klasor")
    a13.add_argument("--kok", default="", metavar="YOL",
                     help="yalniz bu klasor ve alti (orn: 'Public Folders'); "
                          "bos = tum CMS")
    a13.add_argument("--yalniz-klasorler", action="store_true",
                     help="HIC ICERIK GONDERME: yalniz klasorler, uzerlerindeki "
                          "yetkiler ve o yetkide adi gecen kullanici/gruplar. "
                          "Icerigi sonra ayri bir kosuda gonderin")
    a13.add_argument("--tum-agac", action="store_true",
                     help="iskelete CMS'in TUM klasor agacini koy. "
                          "Varsayilan: yalniz secilen klasor ailesi "
                          "(secilenler + altlari + atalari)")
    a13.add_argument("--parca", type=int, default=200, metavar="N",
                     help="paket basina en cok nesne (0 = bolme)")
    a13.add_argument("--iskeletsiz", action="store_true",
                     help="iskelet paketi (klasor agaci + gruplar) uretme")
    # OLCULDU (15.12.2026): bu bayrak zamanlamalari pakete girmekten
    # ALIKOYMAZ. lcm_cli exportDependencies=true ile raporun zamanlanmis
    # orneklerini ID'leri sorguda olmasa bile getiriyor; ayni klasor iki kez
    # paketlendi (biri bu bayrakla) ve IKISINDE DE zamanlama cikti.
    a13.add_argument("--zamanlamasiz", action="store_true",
                     help="yinelenen zamanlamalarin ID'lerini sorguya yazma "
                          "(zamanlamalar yine de bagimlilik olarak pakete "
                          "girer - olculdu)")
    a13.add_argument("--sistemi-de-al", action="store_true", dest="sistemi_de_al",
                     help="sistem klasorlerini de paketle (LCM, Probes, Inboxes, "
                          "Temporary Storage...) - normalde atlanirlar")
    a13.add_argument("--yalniz-plan", action="store_true", dest="yalniz_plan",
                     help="yalniz plani yaz, export yapma")
    a13.add_argument("--haric", default="", metavar="YOL[,YOL...]",
                     dest="haric",
                     help="bu CMS klasorlerini paketleme (tam yol); "
                          "orn: 'User Folders/Ali/~WebIntelligence'")
    a13.add_argument("--kisiselsiz", action="store_true", dest="kisiselsiz",
                     help="kisisel klasorleri (User Folders/... ve "
                          "~WebIntelligence) icinde rapor olsa bile atla")
    a13.add_argument("--degisenler", default="", metavar="TARIH",
                     dest="degisenler",
                     help="YALNIZ bu tarihten sonra kaynakta degisen/yeni "
                          "nesneleri tasi. Ornek: '17.12.2026 16:00' ya da "
                          "'2026-12-17 16:00'. 'son' yazilirsa onceki basarili "
                          "fark kosusunun baslangicindan 1 saat geriden baslar. "
                          "Kayitlar --cikti altinda ayri 'fark-...' klasorune "
                          "yazilir")
    # --- yerele indirmeden dogrudan hedefe (action=promote) ---------------
    a13.add_argument("--hedef-cms", default="", metavar="SUNUCU:6400",
                     dest="hedef_cms",
                     help="verilirse LCMBIAR URETILMEZ: nesneler dogrudan bu "
                          "CMS'e tasinir (disk sismez)")
    a13.add_argument("--hedef-kullanici", default="", dest="hedef_kullanici")
    a13.add_argument("--hedef-parola", default="", dest="hedef_parola",
                     help="bos birakin: gizlice sorulur (HEDEF_PAROLA da olur)")
    a13.add_argument("--hedef-kimlik", default="secEnterprise",
                     dest="hedef_kimlik")
    a13.add_argument("--ayni-sisteme-izin", action="store_true",
                     dest="ayni_sisteme_izin",
                     help="kaynak ile hedef AYNI sistemse de calis (tek "
                          "sunuculu deneme icin); verilmezse goc baslamaz")
    a13.add_argument("--ustune-yazma", action="store_true",
                     dest="ustune_yazma",
                     help="(yalniz --hedef-cms ile) hedefte ayni nesne varsa "
                          "UZERINE YAZMA (varsayilan: uzerine yazar)")
    a13.add_argument("--kismi-dur", action="store_true", dest="kismi_dur",
                     help="'Partial Success' donen her pakette DUR. "
                          "Varsayilanda yalniz yetki/kimlik nesneleri "
                          "gitmediyse goce devam edilir, gitmeyenler "
                          "rapora yazilir")
    _icerik_secenekleri(a13)
    a13.set_defaults(func=cmd_cms_goc)

    a14 = alt.add_parser("cms-geri",
                         help="goc paketlerini HEDEF CMS'e geri yukle")
    a14.add_argument("--cms", required=True, metavar="SUNUCU:6400",
                     help="HEDEF CMS (paketlerin yuklenecegi sistem)")
    a14.add_argument("--kullanici", required=True)
    a14.add_argument("--parola", default="",
                     help="bos birakin: gizlice sorulur (CMS_PAROLA da olur)")
    a14.add_argument("--kimlik", default="secEnterprise",
                     help="secEnterprise | secWinAD | secLDAP | secSAPR3")
    a14.add_argument("--paketler", required=True, metavar="KLASOR",
                     help="lcmbiar dosyalarinin bulundugu klasor")
    a14.add_argument("--ustune-yazma", action="store_true",
                     dest="ustune_yazma",
                     help="hedefte ayni nesne varsa UZERINE YAZMA "
                          "(varsayilan: uzerine yazar)")
    a14.add_argument("--bastan", action="store_true",
                     help="onceki yuklemeyi yok say, hepsini bastan yukle")
    a14.add_argument("--yalniz-plan", action="store_true", dest="yalniz_plan",
                     help="yalniz plani yaz, yukleme yapma")
    a14.add_argument("--kismi-dur", action="store_true", dest="kismi_dur",
                     help="'Partial Success' donen her pakette DUR "
                          "(varsayilanda yetki/kimlik nesneleri icin devam)")
    _icerik_secenekleri(a14)
    a14.set_defaults(func=cmd_cms_geri)

    a4 = alt.add_parser("ara", help="envanterin tamamında ara")
    a4.add_argument("yol")
    a4.add_argument("terim")
    a4.add_argument("--sinir", type=int, default=50)
    a4.set_defaults(func=cmd_ara)
    return p


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    # Depodan okuyan komutlarda dosya yolu yoktur; yalnız dosya bekleyenlerde bak.
    # `model-fark`ta `eski`/`yeni` bir yol DA olabilir depo referansı DA — orada
    # ayrımı komutun kendisi yapar, burada yalnız `--analiz` yolu denetlenir.
    if a.komut == "cms-goc":
        hedef = ""              # kaynak CMS'tir, diskte bir yol yoktur
    elif a.komut == "cms-geri":
        hedef = a.paketler      # paket klasörü gerçekten var olmalı
    elif a.komut == "model-fark":
        hedef = getattr(a, "yol", "")
    elif a.komut == "model-kaydet":
        hedef = a.model
    elif not getattr(a, "depo", None) or a.komut == "kaydet":
        hedef = getattr(a, "yol", None) or getattr(a, "eski", "")
    else:
        hedef = ""
    if hedef and not os.path.exists(hedef):
        print("HATA: yol bulunamadı: %s" % hedef, file=sys.stderr)
        return HATA
    try:
        return a.func(a)
    except FileNotFoundError as exc:
        print("HATA: %s" % exc, file=sys.stderr)
        return HATA
    except Exception as exc:                          # noqa: BLE001
        print("HATA: %s" % exc, file=sys.stderr)
        return HATA


if __name__ == "__main__":
    sys.exit(main())
