"""Raporlama — Excel ve HTML çıktıları (arayüzden bağımsız).

Tk'ye bağımlı DEĞİLDİR; bu yüzden CLI kipinden de kullanılabilir.
`ui/export.py` geriye uyum için buradan yeniden dışa verir.
"""

from __future__ import annotations

from datetime import datetime

from . import __version__

# --------------------------------------------------------------- etki analizi
IMPACT_HEADERS = ["Universe", "Universe Nesnesi", "Klasör", "Sorgu", "Rapor",
                  "CMS Klasörü", "Kesinlik"]


def _impact_rows(impact) -> list[list[str]]:
    """Etki sonucunu düz satırlara indirger (Excel ve HTML aynı veriyi kullanır)."""
    rows: list[list[str]] = []
    for uni, uo in impact.uni_objects:
        klasor = uo.get("folder", "")
        ad = uo.get("name", "")
        kullanim = [m for m in impact.matches
                    if m.uni_object is not None
                    and m.uni_object.get("name", "") == ad
                    and m.uni_object.get("folder", "") == klasor]
        if not kullanim:
            rows.append([uni.name, ad, klasor, "", "(hiçbir raporda kullanılmıyor)",
                         "", ""])
            continue
        for m in kullanim:
            rows.append([uni.name, ad, klasor, m.query.name, m.report.name,
                         m.report.folder or "", m.confidence])
    return rows


def export_impact(impact, path: str) -> None:
    """Etki analizini Excel ya da HTML olarak yazar (uzantıya göre).

    HTML seçeneği bilinçli: etki listesi ekip içinde paylaşılan bir belgedir;
    Excel'i olmayan da tarayıcıda açabilsin.
    """
    rows = _impact_rows(impact)
    if path.lower().endswith((".html", ".htm")):
        _export_impact_html(impact, rows, path)
        return

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Etki Analizi"

    ws.append(["Değişen:", impact.source])
    ws.append(["Özet:", impact.summary()])
    if impact.partial:
        ws.append(["UYARI:", "SQL'i çözülemeyen %d nesne var — liste eksik olabilir"
                   % len(impact.partial)])
    ws.append([])
    bas = ws.max_row + 1

    ws.append(IMPACT_HEADERS)
    hf = PatternFill("solid", fgColor="0B5FA5")
    hfont = Font(bold=True, color="FFFFFF")
    for cell in ws[bas]:
        cell.fill = hf
        cell.font = hfont
        cell.alignment = Alignment(vertical="center")
    for r in rows:
        ws.append(r)

    ws.freeze_panes = ws.cell(row=bas + 1, column=1)
    genislik = [len(h) for h in IMPACT_HEADERS]
    for r in rows:
        for i, v in enumerate(r):
            genislik[i] = max(genislik[i], min(len(str(v)), 60))
    for i, w in enumerate(genislik, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w + 2

    if impact.partial:
        ws2 = wb.create_sheet("Çözülemeyen SQL")
        ws2.append(["Nesne / gerekçe"])
        ws2[1][0].fill = hf
        ws2[1][0].font = hfont
        for u in impact.partial:
            ws2.append([u])
        ws2.column_dimensions["A"].width = 110

    wb.save(path)


def _export_impact_html(impact, rows: list[list[str]], path: str) -> None:
    import html as _h

    def esc(x):
        return _h.escape(str(x or ""))

    satirlar = "\n".join(
        "<tr>" + "".join("<td>%s</td>" % esc(c) for c in r) + "</tr>" for r in rows)
    uyari = ""
    if impact.partial:
        uyari = ("<p class='warn'>⚠ SQL'i çözülemeyen %d nesne var — bu liste "
                 "eksik olabilir.</p><ul>%s</ul>" % (
                     len(impact.partial),
                     "".join("<li>%s</li>" % esc(u) for u in impact.partial[:50])))

    doc = """<!doctype html><html lang="tr"><meta charset="utf-8">
<title>Etki Analizi — %s</title>
<style>
 body{font:14px/1.5 "Segoe UI",system-ui,sans-serif;color:#1d1f20;margin:2rem;background:#f2f2f3}
 h1{font-size:1.35rem;margin:0 0 .25rem}
 .sum{color:#5d5d60;margin:0 0 1rem}
 .warn{color:#b3261e;font-weight:600}
 table{border-collapse:collapse;width:100%%;background:#fff}
 th{background:#2c455d;color:#fff;text-align:left;font-size:.78rem;
    text-transform:uppercase;letter-spacing:.04em;padding:.5rem .6rem}
 td{border-bottom:1px solid #e7e7ea;padding:.4rem .6rem;vertical-align:top}
 tr:hover td{background:#eef6ff}
</style>
<h1>Etki Analizi — %s</h1>
<p class="sum">%s</p>
%s
<table><thead><tr>%s</tr></thead><tbody>
%s
</tbody></table>
</html>""" % (esc(impact.source), esc(impact.source), esc(impact.summary()), uyari,
              "".join("<th>%s</th>" % esc(h) for h in IMPACT_HEADERS), satirlar)
    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)



# ------------------------------------------------------- lineage/denetim raporu
def _yaz_sayfa(wb, baslik: str, basliklar: list[str], satirlar: list[list],
               not_satiri: str = ""):
    """Tek bir Excel sayfası: başlık şeridi, dondurulmuş satır, otomatik genişlik."""
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    ws = wb.create_sheet(baslik[:31])
    bas = 1
    if not_satiri:
        ws.append([not_satiri])
        ws["A1"].font = Font(italic=True, color="5D5D60")
        ws.append([])
        bas = 3
    ws.append(basliklar)
    hf = PatternFill("solid", fgColor="2C455D")
    hfont = Font(bold=True, color="FFFFFF")
    for c in ws[bas]:
        c.fill = hf
        c.font = hfont
        c.alignment = Alignment(vertical="center")
    for r in satirlar:
        ws.append(r)
    ws.freeze_panes = ws.cell(row=bas + 1, column=1)
    gen = [len(h) for h in basliklar]
    for r in satirlar:
        for i, v in enumerate(r):
            if i < len(gen):
                gen[i] = max(gen[i], min(len(str(v)), 70))
    for i, w in enumerate(gen, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w + 2
    return ws


def export_lineage_report(index, path: str, lint_report=None) -> None:
    """Lineage + sağlık denetimi raporunu tek Excel dosyasına yazar.

    BI ekibinin dolaştırdığı belge budur: nesnenin nereden geldiği (lineage),
    neyin kırık olduğu (denetim) ve neyin ölü olduğu tek dosyada.
    Her sayfanın başında **ne anlama geldiğini** söyleyen bir not vardır;
    tabloyu ilk kez gören biri yorum yapabilsin diye.
    """
    from openpyxl import Workbook

    wb = Workbook()
    wb.remove(wb.active)
    s = index.stats

    # --- 1) Özet
    ozet = [
        ["Eşleşen rapor nesnesi (kesin)", s["kesin"]],
        ["Eşleşen rapor nesnesi (olası)", s["olası"]],
        ["Eşleşmeyen rapor nesnesi", s["yok"]],
        ["Eşleşme oranı", "%.0f%%" % (100 * s["oran"])],
        ["İndekslenen kolon", len(index.by_column)],
        ["İndekslenen tablo", len(index.by_table)],
        ["SQL'i çözülemeyen nesne", len(index.unparsed)],
        ["Hiç kullanılmayan universe nesnesi", len(index.unused_objects())],
        ["Sorguda çekilip raporda kullanılmayan", len(index.unused_in_report())],
    ]
    if lint_report is not None:
        c = lint_report.counts()
        ozet += [["Kalite bulgusu — yüksek", c.get("yüksek", 0)],
                 ["Kalite bulgusu — orta", c.get("orta", 0)],
                 ["Kalite bulgusu — düşük", c.get("düşük", 0)]]
    _yaz_sayfa(wb, "Özet", ["Ölçüt", "Değer"], ozet)

    # --- 2) Lineage: her rapor nesnesi nereye bağlanıyor
    satirlar = []
    for m in index.matches:
        uo = m.uni_object or {}
        kolonlar = ""
        if m.universe is not None and uo:
            kolonlar = ", ".join(str(c) for c in index.columns_of(
                m.universe.name, uo.get("name", ""), uo.get("folder", "")))
        satirlar.append([
            m.report.folder or "", m.report.name, m.query.name, m.obj.name,
            m.obj.qualification,
            m.universe.name if m.universe else "",
            uo.get("folder", ""), uo.get("name", ""),
            (uo.get("select", "") or "")[:200], kolonlar,
            m.confidence, m.reason,
            {True: "evet", False: "hayır", None: "bilinmiyor"}[m.used_in_report],
            ", ".join(m.used_by_variables),
        ])
    _yaz_sayfa(
        wb, "Lineage",
        ["CMS Klasörü", "Rapor", "Sorgu", "Rapor Nesnesi", "Tür", "Universe",
         "BL Klasörü", "Universe Nesnesi", "SELECT", "Tablo.Kolon",
         "Kesinlik", "Gerekçe", "Raporda kullanılıyor", "Kullanan değişkenler"],
        satirlar,
        "Her satır: bir raporun bir sorgusundaki bir nesnenin universe karşılığı ve "
        "dayandığı kolonlar. 'Kesinlik' sütunu olası ise eşleşme tahmindir.")

    # --- 3) Eşleşmeyenler (en kritik bulgu)
    _yaz_sayfa(
        wb, "Eşleşmeyenler",
        ["CMS Klasörü", "Rapor", "Sorgu", "Nesne", "Gerekçe"],
        [[m.report.folder or "", m.report.name, m.query.name, m.obj.name, m.reason]
         for m in index.unmatched],
        "Universe'te karşılığı bulunamayan rapor nesneleri. Silinmiş ya da yeniden "
        "adlandırılmış bir universe nesnesini kullanan rapor demektir.")

    # --- 4) Ölü nesneler
    _yaz_sayfa(
        wb, "Kullanılmayan Nesneler",
        ["Universe", "BL Klasörü", "Nesne", "Tür"],
        [[u.name, o.get("folder", ""), o.get("name", ""), o.get("kind", "")]
         for u, o in index.unused_objects()],
        "Bu analizdeki hiçbir raporun kullanmadığı universe nesneleri. Analiz "
        "kapsamı dışında kalan raporlar bunları kullanıyor olabilir.")

    # --- 5) Çekilip kullanılmayanlar
    _yaz_sayfa(
        wb, "Çekilip Kullanılmayan",
        ["CMS Klasörü", "Rapor", "Sorgu", "Nesne", "Tür"],
        [[m.report.folder or "", m.report.name, m.query.name, m.obj.name,
          m.obj.qualification] for m in index.unused_in_report()],
        "Sorgu bu nesneleri çekiyor ama rapor bloklarında ve değişkenlerinde "
        "kullanılmıyorlar; sorguyu boş yere ağırlaştırıyorlar.")

    # --- 6) Rapor değişkenleri
    _yaz_sayfa(
        wb, "Rapor Değişkenleri",
        ["Rapor", "Değişken", "Dayandığı nesneler", "Çözülemeyen gönderme"],
        [[rep.name, v.name, ", ".join(getattr(v, "refs", ()) or ()),
          ", ".join(getattr(v, "unresolved", ()) or ())]
         for rep, v in index.report_variables()],
        "Rapor içinde tanımlı formüller ve dayandıkları nesneler — dolaylı bağımlılık.")

    # --- 7) Kalite denetimi
    if lint_report is not None:
        _yaz_sayfa(
            wb, "Kalite Denetimi",
            ["Önem", "Kod", "Universe", "Hedef", "Bulgu", "Ne yapmalı"],
            [[f.severity, f.code, f.universe, f.target, f.message, f.hint]
             for f in lint_report.findings],
            "IDT'nin Check Integrity denetiminin CMS'e dokunmadan yapılabilen kısmı.")

    # --- 8) Çözülemeyen SQL
    if index.unparsed:
        _yaz_sayfa(wb, "Çözülemeyen SQL", ["Nesne / gerekçe"],
                   [[x] for x in index.unparsed],
                   "Bu nesneler kolon düzeyi etki analizinde EKSİK kalır.")

    wb.save(path)


# ------------------------------------------------------------- veri sözlüğü
def _aciklama_kapsami(model) -> tuple[int, int, int, int]:
    """(açıklamalı tablo, toplam tablo, açıklamalı kolon, toplam kolon)."""
    if model is None:
        return (0, 0, 0, 0)
    tablolar = list(model.tables or ())
    kolonlar = [c for t in tablolar for c in (t.columns or ())]
    return (sum(1 for t in tablolar if (t.comment or "").strip()), len(tablolar),
            sum(1 for c in kolonlar if (c.comment or "").strip()), len(kolonlar))


def export_data_dictionary(index, path: str, model=None, result=None,
                           lint_report=None) -> None:
    """Devir teslim veri sözlüğü — Word (.docx) ya da HTML.

    Kimin için: ekipten ayrılan kişinin bilgisi belgede kalsın; yeni gelen
    "bu rapor nereden besleniyor" sorusunu kimseye sormadan cevaplayabilsin.

    Model verilirse **iş açıklamaları** (PowerDesigner `Comment` alanı) da
    girer. Bu alan çoğu kurumda boştur; boşsa belge bunu **saklamaz**, kapsamı
    yüzdesiyle yazar — çünkü açıklamasız bir sözlük "açıklama yok" demeli,
    açıklama varmış gibi durmamalı.
    """
    from .docxwrite import Belge
    from .parser.textnorm import fold

    yatay = True
    b = Belge(baslik="Veri Sözlüğü", yatay=yatay)
    b.title("Veri Sözlüğü ve Kaynak Zinciri")

    kaynak = (getattr(result, "source", "") or "") if result is not None else ""
    b.p("Üreten: WebI Rapor Analiz %s · %s%s" % (
        __version__, datetime.now().strftime("%d.%m.%Y %H:%M"),
        ("  ·  kaynak: " + kaynak) if kaynak else ""), muted=True)

    # --- 1. Ne var, ne kadarı ölçülebildi ---
    b.h1("1. Kapsam")
    raporlar = list(getattr(result, "reports", None) or ())
    universeler = list(getattr(result, "universe_defs", None) or ())
    icerikli = [u for u in universeler if u.objects]
    s = index.stats if index is not None else {"kesin": 0, "olası": 0, "yok": 0}
    b.table(
        ["Ölçüm", "Değer", "Ne anlama geliyor"],
        [["Rapor", len(raporlar), "Analize giren WebI raporu"],
         ["Universe", "%d (%d içeriği okundu)" % (len(universeler), len(icerikli)),
          "İçeriği okunmayan universe'ün kolon zinciri kurulamaz"],
         ["Kesin eşleşme", s["kesin"], "Rapor nesnesi universe nesnesiyle "
                                       "kimlik ya da tam ad üzerinden bağlandı"],
         ["Olası eşleşme", s["olası"], "Ad benzerliğiyle bağlandı — doğrulanmalı"],
         ["Eşleşmeyen", s["yok"], "Universe'te karşılığı bulunamadı; silinmiş ya "
                                  "da yeniden adlandırılmış olabilir"]],
        [2600, 2200, 8600])

    if index is None or not index.matches:
        b.p("UYARI: eşleşme kurulamadı — aşağıdaki bölümler boş kalacaktır.")

    # --- 2. Modelden gelen iş açıklamaları ---
    if model is not None:
        b.h1("2. Veri tabanı modeli")
        at, tt, ak, tk = _aciklama_kapsami(model)
        b.p(model.summary())
        b.table(
            ["Açıklama alanı", "Dolu", "Toplam", "Kapsam"],
            [["Tablo açıklaması", at, tt, "%%%.0f" % (100 * at / tt) if tt else "-"],
             ["Kolon açıklaması", ak, tk, "%%%.0f" % (100 * ak / tk) if tk else "-"]],
            [4000, 1600, 1600, 1600])
        if tk and ak / tk < 0.25:
            b.p("Modeldeki açıklama alanı büyük ölçüde boştur; bu sözlük "
                "kolonların iş anlamını modelden ÖĞRENEMEZ. Aşağıdaki tablolarda "
                "“Açıklama” sütunu bu yüzden seyrektir — eksiklik sözlükte "
                "değil, modeldedir ve orada doldurulması gerekir.", muted=True)

    # --- 3. Rapor → universe nesnesi → kolon zinciri ---
    b.page_break()
    b.h1("3. Raporlar ve besleyen nesneler")
    if index is not None:
        rapora_gore: dict = {}
        for m in index.matches:
            rapora_gore.setdefault((m.report.folder or "", m.report.name), []).append(m)
        for (klasor, ad) in sorted(rapora_gore):
            b.h2(ad)
            if klasor:
                b.p("CMS klasörü: " + klasor, muted=True)
            satirlar = []
            for m in sorted(rapora_gore[(klasor, ad)],
                            key=lambda x: (x.query.name, x.obj.name)):
                uo = m.uni_object or {}
                kolonlar = ""
                if m.universe is not None and uo.get("name"):
                    an = index.object_sql.get(
                        (fold(m.universe.name), fold(uo.get("folder", "")),
                         fold(uo.get("name", ""))))
                    if an is not None:
                        kolonlar = ", ".join(sorted({r.key.upper() for r in an.refs}))
                satirlar.append([
                    m.query.name, m.obj.name,
                    m.universe.name if m.universe else "—",
                    uo.get("name", "") or "—",
                    kolonlar or "—",
                    m.confidence])
            b.table(["Sorgu", "Rapor nesnesi", "Universe", "Universe nesnesi",
                     "Veri tabanı kolonları", "Kesinlik"], satirlar,
                    [1900, 2400, 1900, 2400, 4200, 1000])

    # --- 4. Kolon sözlüğü: kolondan rapora ---
    b.page_break()
    b.h1("4. Kolon sözlüğü — hangi kolon hangi raporu besliyor")
    b.p("Bir kolonu değiştirmeden önce bakılacak tablo budur.", muted=True)
    model_kolon = {}
    if model is not None:
        for t in model.tables or ():
            for c in t.columns or ():
                model_kolon["%s.%s" % (fold(t.name), fold(c.name))] = (t, c)

    if index is not None:
        satirlar = []
        for anahtar in sorted(index.by_column):
            uni_nesneleri = index.by_column[anahtar]
            raporlar = sorted({r.name for r in
                               index.impact_of_column(*anahtar.split(".", 1)).reports}) \
                if "." in anahtar else []
            t_c = model_kolon.get(anahtar)
            satirlar.append([
                anahtar.upper(),
                (t_c[1].data_type + ("(%s)" % t_c[1].length if t_c[1].length else ""))
                if t_c else "—",
                (t_c[1].comment or t_c[0].comment or "") if t_c else "",
                ", ".join(sorted({o.get("name", "") for _u, o in uni_nesneleri})),
                ", ".join(raporlar) or "(kullanan rapor bulunamadı)"])
        b.table(["Tablo.Kolon", "Tip", "Açıklama", "Universe nesneleri", "Raporlar"],
                satirlar, [3000, 1600, 3000, 3400, 4800])
        if not satirlar:
            b.p("Kolon zinciri kurulamadı: universe içeriği okunmamış. Bu bölüm "
                "ancak CMS'ten universe içeriği çekildiğinde dolar.")

    # --- 5. Bulgular ---
    if lint_report is not None and lint_report.findings:
        b.page_break()
        b.h1("5. Devralanın bilmesi gerekenler")
        b.p("Sağlık denetiminin bulguları — devir teslim sırasında açıkça "
            "konuşulması gereken maddeler.", muted=True)
        b.table(["Önem", "Kapsam", "Hedef", "Bulgu"],
                [[f.severity, f.universe, f.target, f.message]
                 for f in lint_report.findings[:400]],
                [1200, 2600, 3200, 8800])

    if path.lower().endswith((".html", ".htm")):
        raise ValueError("veri sözlüğü yalnız .docx olarak yazılır")
    b.save(path)


# ------------------------------------------------------------ göç envanteri
def export_migration(env, path: str) -> None:
    """Göç envanterini Excel'e yazar — beş sayfa.

    İlk sayfa bilerek **Sınırlar**'dır: bu envanterin neyi ölçemediği,
    okuyanın gözüne ilk çarpan şey olmalı. Bir göç kararı yanlış kapsamla
    verilirse en pahalı hata orada yapılır.
    """
    from openpyxl import Workbook

    wb = Workbook()
    wb.remove(wb.active)

    _yaz_sayfa(wb, "Sınırlar", ["Bu envanterin ölçemedikleri"],
               [[c] for c in env.caveats] + [[""], ["Özet"], [env.summary()]])

    _yaz_sayfa(
        wb, "Raporlar",
        ["Rapor", "CMS Klasörü", "Yük", "Sorgu", "Universe", "Çekilen nesne",
         "Kullanılan", "Çekilip kullanılmayan", "Değişken", "Sekme",
         "Universe kullanmayan sorgular", "Elle çevrilecek"],
        [[r.name, r.folder, r.effort, r.queries, r.universes, r.objects_fetched,
          r.objects_used, len(r.wasted), r.variables, r.tabs,
          ", ".join(r.freehand), ", ".join(r.manual)] for r in env.reports])

    _yaz_sayfa(
        wb, "Paylaşılan katman",
        ["Universe", "Klasör", "Nesne", "Tür", "Kaç rapor", "Raporlar",
         "Kaynak kolonlar"],
        [[s.universe, s.folder, s.name, s.kind, len(s.reports),
          ", ".join(s.reports[:20]), ", ".join(s.columns[:20])]
         for s in env.shared])

    _yaz_sayfa(
        wb, "Taşınmayacaklar",
        ["Universe", "Klasör", "Nesne", "Tür", "Kaynak kolonlar", "Gerekçe"],
        [[s.universe, s.folder, s.name, s.kind, ", ".join(s.columns[:20]),
          "Hiçbir rapor bu nesneye referans vermiyor"] for s in env.dead_objects]
        + [[r.name, r.folder, w, "", "", "Rapor bu nesneyi çekiyor ama hiçbir "
            "yerinde kullanmıyor"]
           for r in env.reports for w in r.wasted])

    _yaz_sayfa(
        wb, "Elle çevrilecekler",
        ["Yapı", "Nerede", "Ne yapmalı"],
        [list(x) for x in env.manual_items])

    _yaz_sayfa(wb, "Kaynak tablolar", ["Tablo"], [[t] for t in env.tables])
    wb.save(path)
