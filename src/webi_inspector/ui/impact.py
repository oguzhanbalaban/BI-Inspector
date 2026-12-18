"""Etki Analizi sayfası — «bunu değiştirsem ne kırılır?»

İki sekme:

**Etki Analizi** — bir kolon, tablo ya da universe nesnesi seçilir; etkilenen
universe nesneleri → sorgular → raporlar → CMS klasörleri ağaç olarak gösterilir.
Bu, `parser.lineage` indeksinin arayüz yüzüdür.

**Sağlık Denetimi** — indeksin yan ürünü olan bulgular: eşleşmeyen rapor
nesneleri (silinmiş/yeniden adlandırılmış universe nesnesi kullanan raporlar),
hiç kullanılmayan universe nesneleri (ölü nesne adayları), data foundation'da
karşılığı olmayan kolonlar ve SQL'i çözülemeyen nesneler.

Tasarım notu: indeks kurmak universe nesnelerinin SQL'ini ayrıştırmayı
gerektirir; büyük arşivlerde bu birkaç saniye sürebilir. Bu yüzden indeks
**tembel** kurulur (sayfa ilk kez kullanıldığında) ve arka planda değil,
kullanıcıya durum yazısı göstererek yapılır — böylece iş bittiğinde sonucun
güncel olduğu kesindir.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Optional

from ..parser import lineage as L
from ..parser.models import AnalysisResult
from . import theme as th
from .i18n import t

# Hedef türleri
KOLON, TABLO, NESNE = "column", "table", "object"


class ImpactPage(ttk.Frame):
    """Etki analizi + sağlık denetimi sayfası."""

    def __init__(self, master, on_status=None):
        super().__init__(master)
        self._result: Optional[AnalysisResult] = None
        self._index: Optional[L.LineageIndex] = None
        self._targets: list[tuple[str, str, str]] = []   # (görünen, tablo, kolon)
        self._on_status = on_status or (lambda _m: None)
        self._impact: Optional[L.Impact] = None
        #: ağaç satırı → ObjectMatch (çift tıklayınca kanıt zinciri açılır)
        self._row_match: dict = {}
        #: yüklenen PowerDesigner modeli (`parser.pdm.DataModel`)
        self._model = None
        self._model_targets: list = []

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True)

        self.tab_impact = ttk.Frame(nb)
        nb.add(self.tab_impact, text=t("imp.tab_impact"))
        self._build_impact(self.tab_impact)

        self.tab_health = ttk.Frame(nb)
        nb.add(self.tab_health, text=t("imp.tab_health"))
        self._build_health(self.tab_health)

        self.tab_diff = ttk.Frame(nb)
        nb.add(self.tab_diff, text=t("imp.tab_diff"))
        self._build_diff(self.tab_diff)

        self.tab_search = ttk.Frame(nb)
        nb.add(self.tab_search, text=t("imp.tab_search"))
        self._build_search(self.tab_search)

        self.tab_model = ttk.Frame(nb)
        nb.add(self.tab_model, text=t("imp.tab_model"))
        self._build_model(self.tab_model)

    # ------------------------------------------------------------- kurulum
    def _build_impact(self, parent):
        ust = ttk.Frame(parent)
        ust.pack(fill="x", padx=th.SP_4, pady=(th.SP_3, 0))

        ttk.Label(ust, text=t("imp.what").upper(), style="Kicker.TLabel").pack(anchor="w")

        satir = ttk.Frame(ust)
        satir.pack(fill="x", pady=(th.SP_2, 0))
        self.kind = tk.StringVar(value=KOLON)
        for deger, etiket in ((KOLON, t("imp.kind_column")),
                              (TABLO, t("imp.kind_table")),
                              (NESNE, t("imp.kind_object"))):
            ttk.Radiobutton(satir, text=etiket, value=deger, variable=self.kind,
                            command=self._fill_targets).pack(side="left", padx=(0, th.SP_4))

        ttk.Label(satir, text=t("imp.search")).pack(side="left", padx=(th.SP_6, th.SP_2))
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *_: self._fill_targets())
        ttk.Entry(satir, textvariable=self.search, width=28).pack(side="left")

        self.btn_run = ttk.Button(satir, text=t("imp.run"), style="Accent.TButton",
                                  command=self._run)
        self.btn_run.pack(side="right")
        ttk.Button(satir, text=t("imp.export"), command=self._export).pack(
            side="right", padx=(0, th.SP_3))

        th.hairline(parent).pack(fill="x", pady=(th.SP_3, 0))

        gövde = ttk.Frame(parent)
        gövde.pack(fill="both", expand=True, padx=th.SP_4, pady=th.SP_3)

        sol = ttk.Frame(gövde)
        sol.pack(side="left", fill="y")
        self.target_list = tk.Listbox(sol, width=38, activestyle="none",
                                      bg=th.BG, fg=th.TEXT, font=th.f_body(10),
                                      highlightthickness=1,
                                      highlightbackground=th.DIVIDER,
                                      selectbackground=th.ACCENT_100,
                                      selectforeground=th.ACCENT_900, borderwidth=0)
        self.target_list.pack(side="left", fill="y", expand=True)
        self.target_list.bind("<Double-Button-1>", lambda e: self._run())
        sb = ttk.Scrollbar(sol, orient="vertical", command=self.target_list.yview)
        sb.pack(side="left", fill="y")
        self.target_list.configure(yscrollcommand=sb.set)

        sağ = ttk.Frame(gövde)
        sağ.pack(side="left", fill="both", expand=True, padx=(th.SP_4, 0))

        self.summary = ttk.Label(sağ, text=t("imp.hint"), style="Muted.TLabel")
        self.summary.pack(anchor="w", pady=(0, th.SP_2))
        self.warn = ttk.Label(sağ, text="", style="Muted.TLabel", foreground=th.DANGER)
        self.warn.pack(anchor="w", pady=(0, th.SP_2))

        self.tree = ttk.Treeview(sağ, columns=("detay",), show="tree headings")
        self.tree.heading("#0", text=t("imp.col_what"))
        self.tree.heading("detay", text=t("imp.col_detail"))
        self.tree.column("#0", width=430, stretch=True)
        self.tree.column("detay", width=320, stretch=True)
        self.tree.pack(side="left", fill="both", expand=True)
        th.tag_tables(self.tree)
        # Rapor satırına çift tıklayınca "neden bu eşleşti?" kanıt zinciri
        self.tree.bind("<Double-Button-1>", self._explain_selected)
        sb2 = ttk.Scrollbar(sağ, orient="vertical", command=self.tree.yview)
        sb2.pack(side="left", fill="y")
        self.tree.configure(yscrollcommand=sb2.set)

    def _build_health(self, parent):
        ust = ttk.Frame(parent)
        ust.pack(fill="x", padx=th.SP_4, pady=(th.SP_3, 0))
        self.health_summary = ttk.Label(ust, text=t("imp.hint"), style="Muted.TLabel")
        self.health_summary.pack(anchor="w")
        düğmeler = ttk.Frame(ust)
        düğmeler.pack(anchor="w", pady=(th.SP_2, 0))
        ttk.Button(düğmeler, text=t("imp.refresh"),
                   command=self._refresh_health).pack(side="left")
        ttk.Button(düğmeler, text=t("imp.full_report"), style="Accent.TButton",
                   command=self._export_report).pack(side="left", padx=(th.SP_3, 0))
        th.hairline(parent).pack(fill="x", pady=(th.SP_3, 0))

        gövde = ttk.Frame(parent)
        gövde.pack(fill="both", expand=True, padx=th.SP_4, pady=th.SP_3)
        self.health_tree = ttk.Treeview(gövde, columns=("detay",), show="tree headings")
        self.health_tree.heading("#0", text=t("imp.col_finding"))
        self.health_tree.heading("detay", text=t("imp.col_detail"))
        self.health_tree.column("#0", width=480, stretch=True)
        self.health_tree.column("detay", width=380, stretch=True)
        self.health_tree.pack(side="left", fill="both", expand=True)
        th.tag_tables(self.health_tree)
        sb = ttk.Scrollbar(gövde, orient="vertical", command=self.health_tree.yview)
        sb.pack(side="left", fill="y")
        self.health_tree.configure(yscrollcommand=sb.set)

    def _build_search(self, parent):
        ust = ttk.Frame(parent)
        ust.pack(fill="x", padx=th.SP_4, pady=(th.SP_3, 0))
        ttk.Label(ust, text=t("imp.search_hint"), style="Muted.TLabel",
                  wraplength=900, justify="left").pack(anchor="w")
        satir = ttk.Frame(ust)
        satir.pack(fill="x", pady=(th.SP_2, 0))
        self.q = tk.StringVar()
        giris = ttk.Entry(satir, textvariable=self.q, width=48)
        giris.pack(side="left")
        giris.bind("<Return>", lambda e: self._run_search())
        ttk.Button(satir, text=t("imp.search_go"), style="Accent.TButton",
                   command=self._run_search).pack(side="left", padx=(th.SP_3, 0))
        self.search_summary = ttk.Label(satir, text="", style="Muted.TLabel")
        self.search_summary.pack(side="left", padx=(th.SP_4, 0))
        th.hairline(parent).pack(fill="x", pady=(th.SP_3, 0))

        gövde = ttk.Frame(parent)
        gövde.pack(fill="both", expand=True, padx=th.SP_4, pady=th.SP_3)
        self.search_tree = ttk.Treeview(gövde, columns=("nerede", "ayrinti"),
                                        show="tree headings")
        self.search_tree.heading("#0", text=t("imp.col_hit"))
        self.search_tree.heading("nerede", text=t("imp.col_where"))
        self.search_tree.heading("ayrinti", text=t("imp.col_detail"))
        self.search_tree.column("#0", width=360, stretch=True)
        self.search_tree.column("nerede", width=330, stretch=True)
        self.search_tree.column("ayrinti", width=330, stretch=True)
        self.search_tree.pack(side="left", fill="both", expand=True)
        th.tag_tables(self.search_tree)
        sb = ttk.Scrollbar(gövde, orient="vertical", command=self.search_tree.yview)
        sb.pack(side="left", fill="y")
        self.search_tree.configure(yscrollcommand=sb.set)

    def _run_search(self):
        from ..parser import search as _search
        self.search_tree.delete(*self.search_tree.get_children())
        if self._result is None:
            self.search_summary.configure(text=t("imp.diff_no_current"))
            return
        sonuc = _search.search(self._result, self.q.get())
        self.search_summary.configure(text=sonuc.summary())
        gruplar = sonuc.by_kind()
        for tür in _search.SIRA:
            vurus = gruplar.get(tür)
            if not vurus:
                continue
            kök = self.search_tree.insert(
                "", "end", open=True, tags=("folder",),
                text="%s  (%d)" % (tür, len(vurus)), values=("", ""))
            for h in vurus[:300]:
                self.search_tree.insert(kök, "end", text="   " + h.label,
                                        values=(h.context, h.detail))
            if len(vurus) > 300:
                self.search_tree.insert(kök, "end", tags=("filter",),
                                        text=t("imp.more") % (len(vurus) - 300),
                                        values=("", ""))

    def _build_diff(self, parent):
        ust = ttk.Frame(parent)
        ust.pack(fill="x", padx=th.SP_4, pady=(th.SP_3, 0))
        ttk.Label(ust, text=t("imp.diff_hint"), style="Muted.TLabel",
                  wraplength=900, justify="left").pack(anchor="w")
        satir = ttk.Frame(ust)
        satir.pack(fill="x", pady=(th.SP_2, 0))
        ttk.Button(satir, text=t("imp.diff_pick"), style="Accent.TButton",
                   command=self._run_diff).pack(side="left")
        self.diff_summary = ttk.Label(satir, text="", style="Muted.TLabel")
        self.diff_summary.pack(side="left", padx=(th.SP_4, 0))
        th.hairline(parent).pack(fill="x", pady=(th.SP_3, 0))

        gövde = ttk.Frame(parent)
        gövde.pack(fill="both", expand=True, padx=th.SP_4, pady=th.SP_3)
        self.diff_tree = ttk.Treeview(gövde, columns=("detay", "etkilenen"),
                                      show="tree headings")
        self.diff_tree.heading("#0", text=t("imp.col_change"))
        self.diff_tree.heading("detay", text=t("imp.col_detail"))
        self.diff_tree.heading("etkilenen", text=t("imp.col_affected"))
        self.diff_tree.column("#0", width=360, stretch=True)
        self.diff_tree.column("detay", width=380, stretch=True)
        self.diff_tree.column("etkilenen", width=260, stretch=True)
        self.diff_tree.pack(side="left", fill="both", expand=True)
        th.tag_tables(self.diff_tree)
        sb = ttk.Scrollbar(gövde, orient="vertical", command=self.diff_tree.yview)
        sb.pack(side="left", fill="y")
        self.diff_tree.configure(yscrollcommand=sb.set)

    def _run_diff(self):
        from tkinter import filedialog, messagebox
        import json
        if self._result is None:
            messagebox.showinfo(t("app.title"), t("imp.diff_no_current"))
            return
        yol = filedialog.askopenfilename(
            title=t("imp.diff_pick"),
            filetypes=[("WebI proje / universe", "*.wiproj *.wiuni"),
                       (t("dlg.all_files"), "*.*")])
        if not yol:
            return
        try:
            from ..parser.serialize import dict_to_result
            with open(yol, encoding="utf-8") as fh:
                onceki = dict_to_result(json.load(fh))
        except Exception as exc:                     # noqa: BLE001
            messagebox.showerror(t("app.title"), "%s\n%s" % (t("imp.diff_fail"), exc))
            return

        from ..parser import diff as _diff
        self._on_status(t("imp.diff_running"))
        self.update_idletasks()
        rapor = _diff.compare(onceki, self._result)
        self._on_status(t("status.ready"))

        self.diff_tree.delete(*self.diff_tree.get_children())
        self.diff_summary.configure(text=rapor.summary())
        if not rapor.changes:
            self.diff_tree.insert("", "end", text=t("imp.diff_same"), values=("", ""))
            return
        # Riskli değişiklikler ayrı bir kök altında — önce onlar görülsün
        riskli = self.diff_tree.insert(
            "", "end", open=True, tags=("folder",),
            text="%s  (%d)" % (t("imp.diff_risky"), len(rapor.risky())),
            values=(t("imp.diff_risky_hint"), ""))
        digeri = self.diff_tree.insert(
            "", "end", open=True, tags=("folder",),
            text="%s  (%d)" % (t("imp.diff_other"),
                               len(rapor.changes) - len(rapor.risky())),
            values=("", ""))
        for c in rapor.changes:
            self.diff_tree.insert(
                riskli if c.risky else digeri, "end",
                text="   %s %s ▸ %s" % (
                    {"eklendi": "＋", "silindi": "－"}.get(c.action, "~"),
                    c.universe, c.target),
                values=(c.detail, ", ".join(c.affected)),
                tags=("measure",) if c.risky else ())

    # ----------------------------------------------------------- veri akışı
    def set_result(self, result: Optional[AnalysisResult]) -> None:
        """Yeni analiz sonucu geldi — indeksi geçersiz kıl (tembel yeniden kurulur)."""
        self._result = result
        self._index = None
        self._impact = None
        self.tree.delete(*self.tree.get_children())
        self.health_tree.delete(*self.health_tree.get_children())
        self.summary.configure(text=t("imp.hint"))
        self.warn.configure(text="")
        self.target_list.delete(0, "end")
        # Yüklü model korunur; yalnız kapsam yeni analize göre yeniden hesaplanır
        if getattr(self, "_model", None) is not None:
            try:
                self._refresh_model()
            except Exception:                    # noqa: BLE001
                pass

    def index(self) -> Optional[L.LineageIndex]:
        """İndeksi (gerekirse kurarak) döndürür."""
        if self._index is None and self._result is not None:
            self._on_status(t("imp.building"))
            self.update_idletasks()
            self._index = L.build_index(self._result)
            self._on_status(t("status.ready"))
        return self._index

    def refresh(self) -> None:
        """Sayfa görünür olduğunda çağrılır."""
        if self._result is None:
            return
        if not self._targets:
            self._fill_targets()

    # ------------------------------------------------------------- hedefler
    def _fill_targets(self) -> None:
        ix = self.index()
        self.target_list.delete(0, "end")
        self._targets = []
        if ix is None:
            return
        ara = (self.search.get() or "").strip()
        araf = L.fold(ara)
        tür = self.kind.get()

        if tür == KOLON:
            for anahtar in sorted(ix.by_column):
                tablo, _, kolon = anahtar.partition(".")
                gör = "%s.%s" % (tablo.upper(), kolon.upper())
                if araf and araf not in anahtar:
                    continue
                self._targets.append((gör, tablo, kolon))
        elif tür == TABLO:
            for tablo in sorted(ix.by_table):
                if araf and araf not in tablo:
                    continue
                self._targets.append((tablo.upper(), tablo, ""))
        else:
            for uk, uni in sorted(ix.universes.items()):
                for uo in uni.objects or ():
                    ad = uo.get("name", "")
                    klasor = uo.get("folder", "")
                    gör = "%s ▸ %s%s" % (uni.name, (klasor + "\\") if klasor else "", ad)
                    if araf and araf not in L.fold(gör):
                        continue
                    self._targets.append((gör, uni.name, ad))

        for gör, _a, _b in self._targets[:5000]:      # aşırı uzun listede tavan
            self.target_list.insert("end", gör)
        self.summary.configure(
            text=t("imp.targets") % (len(self._targets), t("imp.kind_" + {
                KOLON: "column", TABLO: "table", NESNE: "object"}[tür]).lower()))

        # BOŞ LİSTE YANILTICIDIR. Kolon/tablo hedefleri yalnız içeriği OKUNMUŞ
        # universe'lerden gelir; okunmamışsa liste boş kalır ve kullanıcı bunu
        # "etki yok" sanabilir. Doğrusu: "bu analiz henüz bu soruyu cevaplayamaz".
        icerikli = sum(1 for u in ix.universes.values() if u.objects)
        if not self._targets and not ara:
            if not ix.universes:
                self.warn.configure(text=t("imp.no_universe"))
            elif not icerikli:
                self.warn.configure(text=t("imp.no_content") % len(ix.universes))
            else:
                self.warn.configure(text="")
        elif icerikli < len(ix.universes):
            # Kısmi kapsam: liste dolu ama eksik — sessiz kalmak yanıltır
            self.warn.configure(
                text=t("imp.partial_coverage") % (icerikli, len(ix.universes)))
        else:
            self.warn.configure(text="")

    # ---------------------------------------------------------------- etki
    def _run(self) -> None:
        ix = self.index()
        sel = self.target_list.curselection()
        if ix is None or not sel or sel[0] >= len(self._targets):
            return
        gör, a, b = self._targets[sel[0]]
        tür = self.kind.get()
        if tür == KOLON:
            imp = ix.impact_of_column(a, b)
        elif tür == TABLO:
            imp = ix.impact_of_table(a)
        else:
            imp = ix.impact_of_object(a, b)
        self._impact = imp
        self._render(gör, imp)

    def _render(self, baslik: str, imp: L.Impact) -> None:
        self.tree.delete(*self.tree.get_children())
        self._row_match.clear()
        self.summary.configure(text="%s  →  %s" % (baslik, imp.summary()))
        self.warn.configure(
            text=(t("imp.partial") % len(imp.partial)) if imp.partial else "")

        if not imp.uni_objects:
            self.tree.insert("", "end", text=t("imp.none"), values=("",))
            return

        # universe nesnesi → sorgu → rapor
        for uni, uo in imp.uni_objects:
            klasor = uo.get("folder", "")
            etiket = "%s%s" % ((klasor + "\\") if klasor else "", uo.get("name", ""))
            kok = self.tree.insert(
                "", "end", text="🎯 %s ▸ %s" % (uni.name, etiket),
                values=(uo.get("kind", "") or uo.get("dataType", ""),),
                open=True, tags=("folder",))

            kullanim = [m for m in imp.matches
                        if m.uni_object is uo or (
                            m.uni_object is not None
                            and L.fold(m.uni_object.get("name", "")) == L.fold(uo.get("name", ""))
                            and L.fold(m.uni_object.get("folder", "")) == L.fold(klasor))]
            if not kullanim:
                self.tree.insert(kok, "end", text=t("imp.no_report"), values=("",),
                                 tags=("filter",))
                continue

            görülen: dict[tuple, str] = {}
            for m in kullanim:
                ra = (m.report.name, m.query.name)
                if ra not in görülen:
                    görülen[ra] = self.tree.insert(
                        kok, "end", open=True,
                        text="   ▸ %s" % m.query.name,
                        values=(t("imp.query"),))
                dugum = self.tree.insert(
                    görülen[ra], "end",
                    text="      📄 %s" % m.report.name,
                    values=(m.report.folder or "",),
                    tags=("hascontent",) if m.confidence == L.KESIN else ("filter",))
                self._row_match[dugum] = m      # çift tıkla → kanıt zinciri
                # Dolaylı kullanım: nesne bir DEĞİŞKEN formülüne giriyorsa
                # onu da göster — gözden en kolay kaçan bağımlılık budur.
                for vn in m.used_by_variables:
                    self.tree.insert(dugum, "end", text="         ƒ %s" % vn,
                                     values=(t("imp.variable"),), tags=("tab",))
                if m.used_in_report is False:
                    self.tree.insert(dugum, "end", text="         " + t("imp.not_used"),
                                     values=("",), tags=("filter",))

    # ------------------------------------------------------ sağlık denetimi
    def _refresh_health(self) -> None:
        ix = self.index()
        self.health_tree.delete(*self.health_tree.get_children())
        if ix is None:
            return
        s = ix.stats
        self.health_summary.configure(
            text=t("imp.match_rate") % (s["kesin"], s["olası"], s["yok"],
                                        100.0 * s["oran"]))

        def bölüm(baslik, satirlar, ipucu=""):
            kok = self.health_tree.insert(
                "", "end", text="%s  (%d)" % (baslik, len(satirlar)),
                values=(ipucu,), open=bool(satirlar), tags=("folder",))
            for metin, detay in satirlar[:500]:
                self.health_tree.insert(kok, "end", text="   " + metin, values=(detay,))
            if len(satirlar) > 500:
                self.health_tree.insert(kok, "end",
                                        text=t("imp.more") % (len(satirlar) - 500),
                                        values=("",), tags=("filter",))

        eşleşmeyen = [("%s ▸ %s" % (m.report.name, m.obj.name), m.reason)
                      for m in ix.unmatched]
        bölüm(t("imp.h_unmatched"), eşleşmeyen, t("imp.h_unmatched_hint"))

        olası = [("%s ▸ %s" % (m.report.name, m.obj.name), m.reason)
                 for m in ix.matches if m.confidence == L.OLASI]
        bölüm(t("imp.h_uncertain"), olası, t("imp.h_uncertain_hint"))

        ölü = [("%s ▸ %s%s" % (u.name, (o.get("folder", "") + "\\") if o.get("folder") else "",
                               o.get("name", "")), o.get("kind", ""))
               for u, o in ix.unused_objects()]
        bölüm(t("imp.h_dead"), ölü, t("imp.h_dead_hint"))

        öksüz = [("%s ▸ %s" % (u.name, o.get("name", "")), str(r))
                 for u, o, r in ix.orphan_columns()]
        bölüm(t("imp.h_orphan"), öksüz, t("imp.h_orphan_hint"))

        # Sorguda çekilip raporda hiç kullanılmayanlar — sorguyu boş yere ağırlaştırır
        cekilip = [("%s ▸ %s ▸ %s" % (m.report.name, m.query.name, m.obj.name),
                    m.obj.qualification) for m in ix.unused_in_report()]
        bölüm(t("imp.h_fetched_unused"), cekilip, t("imp.h_fetched_unused_hint"))

        # Rapor değişkenleri: neye dayandığı ve çözülemeyen göndermeler
        degiskenler = []
        for rep, v in ix.report_variables():
            detay = ", ".join(getattr(v, "refs", ()) or ())
            coz = getattr(v, "unresolved", ()) or ()
            if coz:
                detay += ("  " if detay else "") + t("imp.var_unresolved") % ", ".join(coz)
            degiskenler.append(("%s ▸ %s" % (rep.name, v.name), detay))
        bölüm(t("imp.h_variables"), degiskenler, t("imp.h_variables_hint"))

        çözülemeyen = [(x, "") for x in ix.unparsed]
        bölüm(t("imp.h_unparsed"), çözülemeyen, t("imp.h_unparsed_hint"))

        # --- Universe kalite denetimi (lint) — önem derecesine göre ayrı ---
        from ..parser import lint as _lint
        rapor = _lint.check(self._result, ix)
        for önem, başlık in ((_lint.YUKSEK, t("imp.h_lint_high")),
                             (_lint.ORTA, t("imp.h_lint_med")),
                             (_lint.DUSUK, t("imp.h_lint_low"))):
            satırlar = [("%s ▸ %s — %s" % (f.universe, f.target, f.message), f.hint)
                        for f in rapor.by_severity(önem)]
            bölüm(başlık, satırlar, t("imp.h_lint_hint"))
        if rapor.skipped:
            self.health_summary.configure(
                text=self.health_summary.cget("text") + "   ·   "
                + t("imp.lint_skipped") % len(rapor.skipped))

    # ------------------------------------------------------------ model
    def _build_model(self, parent):
        ust = ttk.Frame(parent)
        ust.pack(fill="x", padx=th.SP_4, pady=(th.SP_3, 0))
        ttk.Label(ust, text=t("imp.model_hint"), style="Muted.TLabel",
                  wraplength=940, justify="left").pack(anchor="w")

        satir = ttk.Frame(ust)
        satir.pack(fill="x", pady=(th.SP_2, 0))
        ttk.Button(satir, text=t("imp.model_pick"), style="Accent.TButton",
                   command=self._pick_model).pack(side="left")
        self.model_diff_btn = ttk.Button(satir, text=t("imp.model_diff"),
                                         command=self._model_diff, state="disabled")
        self.model_diff_btn.pack(side="left", padx=(th.SP_2, 0))
        ttk.Label(satir, text=t("imp.search")).pack(side="left", padx=(th.SP_6, th.SP_2))
        self.model_q = tk.StringVar()
        self.model_q.trace_add("write", lambda *_: self._fill_model_columns())
        ttk.Entry(satir, textvariable=self.model_q, width=26).pack(side="left")
        self.model_summary = ttk.Label(satir, text="", style="Muted.TLabel")
        self.model_summary.pack(side="left", padx=(th.SP_4, 0))
        th.hairline(parent).pack(fill="x", pady=(th.SP_3, 0))

        gövde = ttk.Frame(parent)
        gövde.pack(fill="both", expand=True, padx=th.SP_4, pady=th.SP_3)

        sol = ttk.Frame(gövde)
        sol.pack(side="left", fill="y")
        ttk.Label(sol, text=t("imp.model_columns").upper(),
                  style="Kicker.TLabel").pack(anchor="w")
        self.model_list = tk.Listbox(sol, width=46, activestyle="none",
                                     bg=th.BG, fg=th.TEXT, font=th.f_body(10),
                                     highlightthickness=1,
                                     highlightbackground=th.DIVIDER,
                                     selectbackground=th.ACCENT_100,
                                     selectforeground=th.ACCENT_900, borderwidth=0)
        self.model_list.pack(side="left", fill="y", expand=True)
        self.model_list.bind("<Double-Button-1>", lambda e: self._model_impact())
        sb = ttk.Scrollbar(sol, orient="vertical", command=self.model_list.yview)
        sb.pack(side="left", fill="y")
        self.model_list.configure(yscrollcommand=sb.set)

        sağ = ttk.Frame(gövde)
        sağ.pack(side="left", fill="both", expand=True, padx=(th.SP_4, 0))
        ttk.Label(sağ, text=t("imp.model_findings").upper(),
                  style="Kicker.TLabel").pack(anchor="w")
        self.model_tree = ttk.Treeview(sağ, columns=("detay",), show="tree headings")
        self.model_tree.heading("#0", text=t("imp.col_finding"))
        self.model_tree.heading("detay", text=t("imp.col_detail"))
        self.model_tree.column("#0", width=430, stretch=True)
        self.model_tree.column("detay", width=380, stretch=True)
        self.model_tree.pack(side="left", fill="both", expand=True)
        th.tag_tables(self.model_tree)
        sb2 = ttk.Scrollbar(sağ, orient="vertical", command=self.model_tree.yview)
        sb2.pack(side="left", fill="y")
        self.model_tree.configure(yscrollcommand=sb2.set)

    def _pick_model(self):
        from tkinter import filedialog, messagebox
        yol = filedialog.askdirectory(title=t("imp.model_pick"))
        if not yol:
            return
        from ..parser import pdm as _pdm
        self._on_status(t("imp.model_loading"))
        self.update_idletasks()
        try:
            self._model = _pdm.parse_path(yol)
        except Exception as exc:                      # noqa: BLE001
            self._on_status(t("status.ready"))
            messagebox.showerror(t("app.title"), "%s\n%s" % (t("imp.model_fail"), exc))
            return
        self._on_status(t("status.ready"))
        if not self._model.tables:
            messagebox.showinfo(t("app.title"), t("imp.model_empty"))
            return
        self.model_diff_btn.configure(state="normal")
        self._refresh_model()

    def _model_diff(self):
        """Yüklü modeli BAŞKA bir sürümüyle karşılaştırır.

        Universe farkı "BI'da ne değişti" der; bu ondan öncesini söyler:
        veri tabanı tarafında ne değişecek ve o değişiklik hangi rapora çarpacak.
        """
        from tkinter import filedialog, messagebox
        if self._model is None:
            messagebox.showinfo(t("app.title"), t("imp.model_need_first"))
            return
        yol = filedialog.askdirectory(title=t("imp.model_diff_pick"))
        if not yol:
            return
        from ..parser import diff as _diff, pdm as _pdm
        self._on_status(t("imp.model_loading"))
        self.update_idletasks()
        try:
            öteki = _pdm.parse_path(yol)
        except Exception as exc:                      # noqa: BLE001
            self._on_status(t("status.ready"))
            messagebox.showerror(t("app.title"), "%s\n%s" % (t("imp.model_fail"), exc))
            return
        if not öteki.tables:
            self._on_status(t("status.ready"))
            messagebox.showinfo(t("app.title"), t("imp.model_empty"))
            return

        # Seçilen klasör ESKİ sürüm sayılır; ekranda duran model YENİ olandır.
        rapor = _diff.compare_models(öteki, self._model, self.index())
        self._on_status(t("status.ready"))

        self.model_tree.delete(*self.model_tree.get_children())
        self.model_summary.configure(text=rapor.summary())
        if not rapor.changes:
            self.model_tree.insert("", "end", text=t("imp.diff_same"), values=("",))
            return
        riskli = self.model_tree.insert(
            "", "end", open=True, tags=("folder",),
            text="%s  (%d)" % (t("imp.diff_risky"), len(rapor.risky())),
            values=(t("imp.diff_risky_hint") if rapor.impact_measurable
                    else t("imp.model_diff_unmeasured"),))
        digeri = self.model_tree.insert(
            "", "end", open=True, tags=("folder",),
            text="%s  (%d)" % (t("imp.diff_other"),
                               len(rapor.changes) - len(rapor.risky())),
            values=("",))
        for c in rapor.changes:
            detay = c.detail
            if c.affected:
                detay += "   → " + ", ".join(c.affected[:6])
            self.model_tree.insert(
                riskli if c.risky else digeri, "end",
                text="   %s %s" % (
                    {"eklendi": "＋", "silindi": "－"}.get(c.action, "~"), c.target),
                values=(detay,),
                tags=("measure",) if c.risky else ())

    def _refresh_model(self):
        """Model yüklendikten sonra kapsam + tutarsızlıkları gösterir."""
        from ..parser import lint as _lint, pdm as _pdm
        ix = self.index()
        if self._model is None:
            return
        self.model_tree.delete(*self.model_tree.get_children())

        özet = self._model.summary()
        if ix is not None:
            eş = _pdm.match_columns(self._model, ix.by_column.keys())
            özet += "  ·  " + eş.summary()
        self.model_summary.configure(text=özet)
        self._fill_model_columns()

        if ix is None:
            return
        rapor = _lint.check_model(self._model, ix, self._result)

        def bölüm(başlık, bulgular, ipucu=""):
            kök = self.model_tree.insert(
                "", "end", text="%s  (%d)" % (başlık, len(bulgular)),
                values=(ipucu,), open=bool(bulgular), tags=("folder",))
            for f in bulgular[:400]:
                self.model_tree.insert(
                    kök, "end", text="   %s ▸ %s" % (f.universe, f.target),
                    values=("%s — %s" % (f.message, f.hint),),
                    tags=("measure",) if f.severity == _lint.YUKSEK else ())
            if len(bulgular) > 400:
                self.model_tree.insert(kök, "end", tags=("filter",),
                                       text=t("imp.more") % (len(bulgular) - 400),
                                       values=("",))

        for önem, başlık in ((_lint.YUKSEK, t("imp.h_lint_high")),
                             (_lint.ORTA, t("imp.h_lint_med"))):
            bölüm(başlık, rapor.by_severity(önem))

    def _fill_model_columns(self):
        """Model kolonlarını, BI'da kaç yerde kullanıldığıyla listeler."""
        self.model_list.delete(0, "end")
        self._model_targets = []
        if self._model is None:
            return
        ix = self.index()
        ara = L.fold((self.model_q.get() or "").strip())
        for tbl in self._model.tables:
            for c in tbl.columns:
                anahtar = "%s.%s" % (L.fold(tbl.name), L.fold(c.name))
                if ara and ara not in anahtar:
                    continue
                n = len(ix.by_column.get(anahtar, ())) if ix else 0
                işaret = "●" if n else "○"      # dolu = BI kullanıyor
                self._model_targets.append((tbl.name, c.name))
                self.model_list.insert(
                    "end", "%s %s.%s%s" % (işaret, tbl.name, c.name,
                                           ("  (%d nesne)" % n) if n else ""))
                if len(self._model_targets) >= 5000:
                    return

    def _model_impact(self):
        """Seçili model kolonundan raporlara in — Etki sekmesine geçer."""
        from tkinter import messagebox
        sec = self.model_list.curselection()
        ix = self.index()
        if not sec or ix is None or sec[0] >= len(self._model_targets):
            return
        tablo, kolon = self._model_targets[sec[0]]
        imp = ix.impact_of_column(tablo, kolon)
        if not imp.uni_objects:
            messagebox.showinfo(t("app.title"),
                                t("imp.model_unused") % ("%s.%s" % (tablo, kolon)))
            return
        self._impact = imp
        self.kind.set(KOLON)
        self._render("%s.%s" % (tablo, kolon), imp)
        try:                                   # Etki sekmesine geç
            self.winfo_children()[0].select(0)
        except Exception:                      # noqa: BLE001
            pass

    # ------------------------------------------------- "neden bu eşleşti?"
    def _explain_selected(self, _event=None) -> None:
        """Seçili rapor satırının kanıt zincirini ayrı pencerede gösterir."""
        sec = self.tree.selection()
        m = self._row_match.get(sec[0]) if sec else None
        ix = self.index()
        if m is None or ix is None:
            return

        pen = tk.Toplevel(self)
        pen.title(t("imp.why_title") % m.obj.name)
        pen.configure(bg=th.BG)
        pen.geometry("860x560")
        try:
            pen.transient(self.winfo_toplevel())
        except Exception:                            # noqa: BLE001
            pass

        ttk.Label(pen, text=t("imp.why_hint"), style="Muted.TLabel",
                  wraplength=800, justify="left").pack(
            anchor="w", padx=th.SP_4, pady=(th.SP_4, th.SP_2))
        th.hairline(pen).pack(fill="x")

        çerçeve = ttk.Frame(pen)
        çerçeve.pack(fill="both", expand=True, padx=th.SP_4, pady=th.SP_3)
        metin = tk.Text(çerçeve, wrap="word", font=th.f_body(10), relief="flat",
                        bg=th.BG, fg=th.TEXT, padx=th.SP_3, pady=th.SP_3,
                        highlightthickness=1, highlightbackground=th.DIVIDER)
        metin.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(çerçeve, orient="vertical", command=metin.yview)
        sb.pack(side="left", fill="y")
        metin.configure(yscrollcommand=sb.set)

        metin.tag_configure("bas", font=th.f_body(10, "bold"), foreground=th.ACCENT_800)
        metin.tag_configure("alt", foreground=th.NEUTRAL_700)
        metin.tag_configure("uyari", foreground=th.DANGER,
                            font=th.f_body(10, "bold"))
        for baslik, deger in ix.explain(m):
            alt = baslik.startswith(" ")
            etiket = "uyari" if ("⚠" in baslik or "HAYIR" in str(deger)) else (
                "alt" if alt else "bas")
            metin.insert("end", "%-24s" % baslik.strip(), etiket)
            metin.insert("end", "  %s\n" % deger, "alt" if alt else "")
        metin.configure(state="disabled")

        ttk.Button(pen, text=t("common.close"), command=pen.destroy).pack(
            anchor="e", padx=th.SP_4, pady=(0, th.SP_4))

    def _export_report(self) -> None:
        """Lineage + denetim raporunun tamamını tek Excel dosyasına yazar."""
        from tkinter import filedialog, messagebox
        ix = self.index()
        if ix is None:
            messagebox.showinfo(t("app.title"), t("imp.diff_no_current"))
            return
        yol = filedialog.asksaveasfilename(
            defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
            initialfile="lineage-denetim-raporu.xlsx")
        if not yol:
            return
        from ..parser import lint as _lint
        from .export import export_lineage_report
        self._on_status(t("imp.building"))
        self.update_idletasks()
        try:
            export_lineage_report(ix, yol, _lint.check(self._result, ix))
        except Exception as exc:                     # noqa: BLE001
            self._on_status(t("status.ready"))
            messagebox.showerror(t("app.title"), "%s\n%s" % (t("imp.export_fail"), exc))
            return
        self._on_status(t("status.ready"))
        messagebox.showinfo(t("app.title"), t("imp.exported") % yol)

    # ------------------------------------------------------- dışa aktarma
    def _export(self) -> None:
        from tkinter import filedialog, messagebox
        if self._impact is None:
            messagebox.showinfo(t("app.title"), t("imp.nothing_export"))
            return
        yol = filedialog.asksaveasfilename(
            defaultextension=".xlsx",
            filetypes=[("Excel", "*.xlsx"), ("HTML", "*.html")],
            initialfile="etki-analizi.xlsx")
        if not yol:
            return
        from .export import export_impact
        try:
            export_impact(self._impact, yol)
        except Exception as exc:                     # noqa: BLE001
            messagebox.showerror(t("app.title"), "%s\n%s" % (t("imp.export_fail"), exc))
            return
        messagebox.showinfo(t("app.title"), t("imp.exported") % yol)
