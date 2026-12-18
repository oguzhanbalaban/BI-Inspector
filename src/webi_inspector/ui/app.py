"""WebI Rapor Analiz — Tkinter masaüstü arayüzü.

Bir .wid dosyası, .wid içeren bir klasör ya da .biar/.lcmbiar seçtirir;
raporlardaki tüm universe nesnelerini (dimension/measure) tablolar hâlinde
gösterir ve Excel/CSV'ye aktarır.
"""

from __future__ import annotations

import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ..parser import DIMENSION, MEASURE, AnalysisResult, analyze_path
from ..parser.models import WebiObject, resolve_aliases
from . import theme as th
from . import icons
from .export import export_csv, export_xlsx
from .i18n import LANGUAGES, get_language, load_saved_language, set_language, t
from .scrollframe import ScrollFrame
from .sidebar import Sidebar
from .statusbar import StatusBar, SummaryStrip

# Ana tablo kolonları: (anahtar, başlık, genişlik)
# Not: Veri Tipi / Agregasyon / Açıklama tabloda gösterilmez ama veri modelinde
# durur — Rapor Ağacı ayrıntısında ve Excel/CSV dışa aktarmada yer alır.
COLUMNS = [
    ("folder", "col.folder", 200),
    ("report", "col.report", 210),
    ("query", "col.query", 130),
    ("name", "col.name", 260),
    ("qualification", "col.qualification", 100),
    ("universe", "col.universe", 250),
]

# Kolon anahtarı -> WebiObject alanı (sıralama için)
COL_ATTR = {
    "folder": "folder",
    "report": "report_name",
    "query": "query_name",
    "name": "name",
    "qualification": "qualification",
    "universe": "universe",
}


class WebiInspectorApp(ttk.Frame):
    def __init__(self, master: tk.Tk):
        load_saved_language()          # kayıtlı dil tercihi (varsayılan: tr)
        super().__init__(master, padding=0)
        self.master = master
        self.result: AnalysisResult | None = None
        self._sort_key: str | None = None
        self._sort_reverse: bool = False
        self._search_after: str | None = None
        self._lazy_queries: dict[str, object] = {}   # tree düğümü -> Query (tembel yükleme)

        master.title(t("app.title"))
        # PENCERE EKRANDAN BÜYÜK OLMASIN — canlıda bulunan hata.
        # Burada koşulsuz "1360x860" veriliyordu. Kısa ekranlı bir BO sunucusu
        # konsolunda (ölçüldü: görünür yükseklik ~810 px) pencerenin ALTI
        # ekranın dışında kalıyor; "CMS'ten İndir → 3. adım"daki İndir düğmesi
        # tam o bölgeye denk geldiği için kullanıcı düğmeye hiç ulaşamıyordu —
        # pencereyi küçültmek de işe yaramıyor, çünkü minsize de ekrandan
        # büyüktü. İstenen boy artık ekrana sığacak şekilde kırpılıyor.
        master.update_idletasks()
        _ekran_g = master.winfo_screenwidth()
        _ekran_y = master.winfo_screenheight()
        # Pay: pencere çerçevesi + görev çubuğu.
        _g = max(800, min(1360, _ekran_g - 40))
        _y = max(520, min(860, _ekran_y - 80))
        master.geometry(f"{_g}x{_y}")
        # En küçük boy da ekranı aşmamalı, yoksa pencere hiç küçültülemez.
        master.minsize(min(1080, _g), min(640, _y))

        self._init_style()
        # Üst panel katlama tercihi (kalıcı) — arayüz kurulmadan önce okunur
        from ..parser import settings as _st0
        self._chrome_collapsed = bool(_st0.get("ui_chrome_collapsed"))
        self.pack(fill="both", expand=True)
        self._build_menu()
        self._build_shell()
        self._build_toolbar()
        self._build_summary()
        self._build_filterbar()
        self._build_notebook()
        self._build_statusbar()

        self._show_home()          # açılışta Ana Sayfa
        self._set_status(t("status.ready"))

    # ------------------------------------------------------------------ style
    # Bütün görsel değerler ui/theme.py'dedir (Industry: çelik mavisi vurgu,
    # açık teknik zemin, kare köşe, hairline kenar). Aşağıdaki C_* adları
    # eski koddaki kullanımlar bozulmasın diye theme'e bağlanır.
    C_BG = th.BG
    C_SURFACE = th.BG
    C_PRIMARY = th.ACCENT
    C_PRIMARY_DK = th.ACCENT_600
    C_TEXT = th.TEXT
    C_MUTED = th.NEUTRAL_600
    C_BORDER = th.DIVIDER
    C_HEAD_BG = th.BG
    C_HEAD_FG = th.ACCENT_800
    C_SEL = th.ACCENT_100
    C_STATUS_BG = th.NEUTRAL_200
    C_STATUS_FG = th.NEUTRAL_800
    C_TAB_IDLE = th.BG

    # Filtre çubuğunun görüneceği sayfalar (kenar çubuğu ve Görünüm menüsü ortak)
    _ANALYSIS_PAGES = ("objects", "tree", "universe", "universes")

    def _init_style(self):
        th.apply_theme(ttk.Style(), self.master)

    # ------------------------------------------------------------------ kabuk
    def _build_shell(self):
        """Sol gruplu kenar çubuğu + sağdaki içerik kolonu."""
        self.sidebar = Sidebar(self, self._sidebar_select, self._open_settings)
        self.sidebar.pack(side="left", fill="y")
        th.hairline(self, "v").pack(side="left", fill="y")
        self.main = ttk.Frame(self)
        self.main.pack(side="left", fill="both", expand=True)

    def _sidebar_select(self, key: str):
        """Kenar çubuğundan sayfa seçimi (Görünüm menüsüyle aynı durumu sürer)."""
        self.v_page.set(key)
        self._set_chrome(key in self._ANALYSIS_PAGES)
        self._show_selected_page()

    # ------------------------------------------------------------------- menü
    def _build_menu(self):
        """File / Edit / View / Settings menü çubuğu."""
        bar = tk.Menu(self.master)
        self.master.configure(menu=bar)
        self.menubar = bar

        # --- File ---
        m_file = tk.Menu(bar, tearoff=0)
        m_file.add_command(label=t("menu.file.new"), accelerator="Ctrl+N",
                           command=self._project_new)
        m_file.add_separator()
        m_file.add_command(label=t("menu.file.import_file"), command=self._pick_file)
        m_file.add_command(label=t("menu.file.import_folder"), command=self._pick_folder)
        m_file.add_separator()
        m_file.add_command(label=t("menu.file.export_xlsx"), command=self._export_xlsx)
        m_file.add_command(label=t("menu.file.export_csv"), command=self._export_csv)
        m_file.add_command(label=t("menu.file.export_dict"),
                           command=self._export_dictionary)
        m_file.add_command(label=t("menu.file.export_migration"),
                           command=self._export_migration)
        m_file.add_command(label=t("menu.file.export_uni"),
                           command=self._universes_export)
        m_file.add_command(label=t("menu.file.import_uni"),
                           command=self._universes_import)
        m_file.add_separator()
        m_file.add_command(label=t("menu.file.cms"), command=self._show_cms_only)
        m_file.add_separator()
        m_file.add_command(label=t("menu.file.save"), accelerator="Ctrl+S",
                           command=self._project_save)
        m_file.add_command(label=t("menu.file.save_as"), command=self._project_save_as)
        m_file.add_command(label=t("menu.file.open"), accelerator="Ctrl+O",
                           command=self._project_open)

        self.m_recent = tk.Menu(m_file, tearoff=0)
        m_file.add_cascade(label=t("menu.file.recent"), menu=self.m_recent)
        self._refresh_recent_menu()
        m_file.add_separator()
        m_file.add_command(label=t("menu.file.store"), command=self._store_save)
        m_file.add_separator()
        m_file.add_command(label=t("menu.file.exit"), command=self._on_exit)
        bar.add_cascade(label=t("menu.file"), menu=m_file)

        # --- Edit ---
        m_edit = tk.Menu(bar, tearoff=0)
        m_edit.add_command(label=t("menu.edit.lcmbiar"),
                           command=self._edit_lcmbiar)
        m_edit.add_command(label=t("menu.edit.rename"),
                           command=self._rename_file)
        bar.add_cascade(label=t("menu.edit"), menu=m_edit)

        # --- View --- (sayfa geçişi; sekme şeridi gizlidir)
        m_view = tk.Menu(bar, tearoff=0)
        self.v_page = tk.StringVar(value="objects")
        self.v_show_filters = tk.BooleanVar(value=False)
        m_view.add_radiobutton(label=t("menu.view.home"), value="home", variable=self.v_page,
                               command=self._show_home)
        m_view.add_separator()
        # 'Analiz Sayfası' bir CASCADE'dir: üzerine gelinince alt sayfalar açılır.
        # (Ayrı bir '↳ Analiz alt sayfaları' satırı olarak durmuyor.)
        m_sub = tk.Menu(m_view, tearoff=0)
        for key, label in (("objects", t("menu.view.objects")),
                           ("tree", t("menu.view.tree")),
                           ("universe", t("menu.view.universe")),
                           ("universes", t("menu.view.universes")),
                           ("schema", t("menu.view.schema")),
                           ("df", t("tab.df").strip()),
                           ("impact", t("menu.view.impact"))):
            m_sub.add_radiobutton(label=label, value=key, variable=self.v_page,
                                  command=self._show_selected_page)
        m_view.add_cascade(label=t("menu.view.analysis"), menu=m_sub)
        m_view.add_separator()
        for key, label in (("cms", t("menu.view.cms")),
                           ("notes", t("menu.view.notes"))):
            m_view.add_radiobutton(label=label, value=key, variable=self.v_page,
                                   command=self._show_selected_page)
        m_view.add_separator()
        m_view.add_checkbutton(label=t("menu.view.filters"), variable=self.v_show_filters,
                               command=self._apply_filter_visibility)
        m_view.add_separator()
        m_view.add_command(label=t("menu.view.cms_only"), command=self._show_cms_only)
        bar.add_cascade(label=t("menu.view"), menu=m_view)

        # --- Settings ---
        m_set = tk.Menu(bar, tearoff=0)
        m_set.add_command(label=t("menu.settings.paths"),
                          command=self._open_settings)
        m_set.add_separator()
        m_lang = tk.Menu(m_set, tearoff=0)
        self.v_lang = tk.StringVar(value=get_language())
        for code, label in LANGUAGES:
            m_lang.add_radiobutton(label=label, value=code, variable=self.v_lang,
                                   command=self._change_language)
        m_set.add_cascade(label=t("menu.settings.language"), menu=m_lang)
        m_set.add_separator()
        m_set.add_command(label=t("menu.settings.unimap"),
                          command=self._open_unimap)
        m_set.add_command(label=t("menu.settings.env"), command=self._show_env_info)
        bar.add_cascade(label=t("menu.settings"), menu=m_set)

        self.master.bind_all("<Control-n>", lambda e: self._project_new())
        self.master.bind_all("<Control-s>", lambda e: self._project_save())
        self.master.bind_all("<Control-o>", lambda e: self._project_open())

    # ---------------------------------------------------------------- toolbar
    def _build_toolbar(self):
        bar = ttk.Frame(self.main, padding=(th.SP_6, th.SP_4))
        bar.pack(fill="x")
        self.toolbar = bar

        ttk.Button(bar, text=t("toolbar.pick_file"),
                   command=self._pick_file).pack(side="left")
        ttk.Button(bar, text=t("toolbar.pick_folder"),
                   command=self._pick_folder).pack(side="left", padx=(6, 0))

        self.path_var = tk.StringVar()
        entry = ttk.Entry(bar, textvariable=self.path_var)
        entry.pack(side="left", fill="x", expand=True, padx=8)

        ttk.Button(bar, text=t("toolbar.analyze"), style="Accent.TButton",
                   command=self._analyze).pack(side="left")
        ttk.Button(bar, text=t("toolbar.reset"), command=self._reset).pack(
            side="left", padx=(6, 0))
        # Kaydetme menüde saklıydı; analiz sonucunu dosyaya almak en sık
        # yapılan iş olduğu için araç çubuğuna da kondu (Ctrl+S ile aynı).
        save_btn = ttk.Button(bar, text=t("toolbar.save"), command=self._project_save)
        save_btn.pack(side="left", padx=(6, 0))
        self._tooltip(save_btn, t("toolbar.save_hint"))

    def _tooltip(self, widget, text: str):
        """Basit ipucu balonu — ttk'da yerleşik yok."""
        box = {"win": None}

        def show(_e=None):
            if box["win"] or not text:
                return
            x = widget.winfo_rootx() + 10
            y = widget.winfo_rooty() + widget.winfo_height() + 4
            win = tk.Toplevel(widget)
            win.wm_overrideredirect(True)
            win.wm_geometry(f"+{x}+{y}")
            tk.Label(win, text=text, justify="left", wraplength=320,
                     bg="#ffffe0", fg=th.TEXT, relief="solid", borderwidth=1,
                     font=th.f_body(9), padx=6, pady=4).pack()
            box["win"] = win

        def hide(_e=None):
            if box["win"]:
                box["win"].destroy()
                box["win"] = None

        widget.bind("<Enter>", show)
        widget.bind("<Leave>", hide)
        widget.bind("<ButtonPress>", hide)

    # ---------------------------------------------------------------- summary
    def _build_summary(self):
        """Üst özet şeridi — rapor/sorgu/nesne sayıları canlı hücrelerde."""
        self.summary = SummaryStrip(self.main)
        self.summary.pack(fill="x")
        self.summary_wrap = self.summary      # _set_chrome bu adı kullanıyor
        self.summary_var = tk.StringVar(value="")

    # -------------------------------------------------------------- filterbar
    # Sütun bazlı filtre kutularının genişlikleri
    _FILTER_WIDTHS = {
        "folder": 20, "report": 20, "query": 14, "name": 22,
        "qualification": 12, "universe": 22,
    }

    def _build_filterbar(self):
        # --- Her zaman görünen ince kontrol çubuğu ---
        ctrl = ttk.Frame(self.main, padding=(th.SP_6, th.SP_2))
        ctrl.pack(fill="x")
        self.filter_ctrl = ctrl
        self._filters_visible = True
        self.toggle_btn = ttk.Button(ctrl, text=t("filter.button"),
                                     command=self._toggle_filters)
        self.toggle_btn.pack(side="left")
        ttk.Button(ctrl, text=t("common.clear"), command=self._clear_filters).pack(
            side="left", padx=(6, 0))
        # Not: Export butonu kaldırıldı — File ▸ Dışa Aktar menüsünden yönetiliyor.

        # Üst paneli (araç çubuğu + özet şeridi) katla/aç. Universe tabloları
        # ekranın altında sıkışıyordu; bu düğme onlara ~140 piksel kazandırıyor.
        # Tercih kalıcı ayarlara yazılır, uygulama açılışında geri gelir.
        self.chrome_btn = ttk.Button(ctrl, command=self._toggle_chrome)
        self.chrome_btn.pack(side="right")

        # --- Katlanabilir filtre paneli ---
        self.filter_panel = ttk.Frame(self.main, padding=(th.SP_6, th.SP_1))
        self.filter_panel.pack(fill="x")

        # Global arama (tüm sütunlar)
        grow = ttk.Frame(self.filter_panel)
        grow.pack(fill="x", pady=(0, 4))
        ttk.Label(grow, text=t("filter.search_all"),
                  font=th.f_body(10, "bold")).pack(side="left")
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._schedule_refresh())
        ttk.Entry(grow, textvariable=self.search_var, width=44).pack(
            side="left", padx=(6, 0))

        # Sütun bazlı filtre kutuları (her sütun için ayrı arama)
        colrow = ttk.Frame(self.filter_panel)
        colrow.pack(fill="x")
        self.col_filter_vars: dict[str, tk.StringVar] = {}
        for key, title, _w in COLUMNS:
            cell = ttk.Frame(colrow)
            cell.pack(side="left", padx=(0, 6))
            ttk.Label(cell, text=t(title), style="Muted.TLabel").pack(anchor="w")
            var = tk.StringVar()
            var.trace_add("write", lambda *_: self._schedule_refresh())
            ttk.Entry(cell, textvariable=var,
                      width=self._FILTER_WIDTHS.get(key, 12)).pack()
            self.col_filter_vars[key] = var

        # Uygulama açılışında filtre paneli gizli başlar
        self.filter_panel.pack_forget()
        self._filters_visible = False

    def _toggle_filters(self):
        """'Filtre' butonu: filtre panelini gösterir/gizler."""
        if self._filters_visible:
            self.filter_panel.pack_forget()
        else:
            self.filter_panel.pack(fill="x", before=self.notebook)
        self._filters_visible = not self._filters_visible

    def _clear_filters(self):
        self.search_var.set("")
        for var in self.col_filter_vars.values():
            var.set("")
        self._refresh_all_views()

    # -------------------------------------------------------------- notebook
    def _build_notebook(self):
        # Sayfa başlığı + sağ üstte Ana Sayfa butonu (her sayfada görünür)
        head = ttk.Frame(self.main, padding=(th.SP_6, th.SP_3, th.SP_6, th.SP_1))
        head.pack(fill="x")
        self.page_title = tk.StringVar(value="")
        ttk.Label(head, textvariable=self.page_title,
                  font=th.f_head(14)).pack(side="left")
        self.home_btn = ttk.Button(head, text=t("page.home_btn"), command=self._show_home)
        self.home_btn.pack(side="right")
        self.page_head = head

        # Sekme şeridi gizli: sayfa geçişi View menüsünden yapılır
        nb = ttk.Notebook(self.main, style="Tabless.TNotebook")
        nb.pack(fill="both", expand=True, padx=th.SP_6, pady=(0, th.SP_2))
        self.notebook = nb
        nb.bind("<<NotebookTabChanged>>", self._on_page_changed)

        # Sayfa: ANA SAYFA (açılışta gelir)
        page_home = self.page_home = ttk.Frame(nb)
        nb.add(page_home, text="  " + t("page.home") + "  ")
        self._build_home(page_home)

        # Sayfa: CMS BAĞLANTISI — bağlantı bilgilerinin tek kaynağı
        tab_conn = self.tab_conn = ttk.Frame(nb)
        nb.add(tab_conn, text="  " + t("page.conn") + "  ")
        self._build_conn_page(tab_conn)

        # Sayfa: ANALİZ — içinde görünür sekmeli 3 alt sayfa
        page_analysis = self.page_analysis = ttk.Frame(nb)
        nb.add(page_analysis, text="  " + t("page.analysis") + "  ")
        sub = self.sub_nb = ttk.Notebook(page_analysis)
        sub.pack(fill="both", expand=True)
        sub.bind("<<NotebookTabChanged>>", self._on_subpage_changed)

        tab_all = self.tab_all = ttk.Frame(sub)
        sub.add(tab_all, text=t("tab.objects"))
        self.tree = self._make_table(tab_all)

        tab_tree = self.tab_tree = ttk.Frame(sub)
        sub.add(tab_tree, text=t("tab.tree"))
        self.report_tree = self._make_report_tree(tab_tree)

        tab_uni = self.tab_uni = ttk.Frame(sub)
        sub.add(tab_uni, text=t("tab.universe"))
        self.uni_tree = self._make_universe_tree(tab_uni)

        # Analiz alt sayfası: arşivdeki universe tanımları + nesneleri
        tab_unidefs = self.tab_unidefs = ttk.Frame(sub)
        sub.add(tab_unidefs, text=t("tab.universes"))
        self._build_universe_tab(tab_unidefs)

        # Analiz alt sayfası: şema diyagramı (tablolar + join'ler + PK'ler)
        tab_schema = self.tab_schema = ttk.Frame(sub)
        sub.add(tab_schema, text=t("tab.schema"))
        self._build_schema_page(tab_schema)

        # Analiz alt sayfası: Data Foundation — IDT konumlarıyla birebir
        tab_df = self.tab_df = ttk.Frame(sub)
        sub.add(tab_df, text=t("tab.df"))
        self._build_df_page(tab_df)

        # Analiz alt sayfası: Etki Analizi (lineage) + sağlık denetimi
        from .impact import ImpactPage
        tab_impact = self.tab_impact = ImpactPage(sub, on_status=self._set_status)
        sub.add(tab_impact, text=t("tab.impact"))

        # Sayfa: CMS'ten indirme
        tab_cms = self.tab_cms = ttk.Frame(nb)
        nb.add(tab_cms, text="  " + t("page.cms") + "  ")
        self._build_cms_tab(tab_cms)

        # Sayfa: göç paketlerini HEDEF CMS'e geri yükleme
        tab_restore = self.tab_restore = ttk.Frame(nb)
        nb.add(tab_restore, text="  " + t("page.restore") + "  ")
        self._build_restore_tab(tab_restore)

        # Sayfa: Notlar / Uyarılar
        tab_notes = self.tab_notes = ttk.Frame(nb)
        nb.add(tab_notes, text="  " + t("page.notes") + "  ")
        self.notes_text = tk.Text(tab_notes, wrap="word", font=th.f_body(10),
                                  padx=th.SP_4, pady=th.SP_4, relief="flat", bg=th.BG)
        self.notes_text.pack(fill="both", expand=True)
        self.notes_text.configure(state="disabled")

    # -------------------------------------------------- görünüm (View) yönetimi
    # Ana sayfalar: analiz (3 alt sekmeli) · cms · notes
    def _page_frame(self, key: str):
        return {"home": self.page_home, "analysis": self.page_analysis,
                "conn": self.tab_conn,
                "cms": self.tab_cms, "restore": self.tab_restore,
                "notes": self.tab_notes}.get(key, self.page_home)

    # -------------------------------------------------- şema diyagramı sayfası
    def _build_schema_page(self, parent):
        """Universe şema diyagramı — yıldız düzeni, PK'ler, join kardinaliteleri."""
        from .schema import SchemaCanvas

        wrap = ttk.Frame(parent, padding=(th.SP_4, th.SP_3))
        wrap.pack(fill="both", expand=True)
        wrap.rowconfigure(1, weight=1)
        wrap.columnconfigure(0, weight=1)

        bar = ttk.Frame(wrap)
        bar.grid(row=0, column=0, sticky="ew", pady=(0, th.SP_2))
        ttk.Label(bar, text=t("schema.universe")).pack(side="left")
        self.schema_uni = tk.StringVar()
        self.schema_uni_box = ttk.Combobox(bar, textvariable=self.schema_uni,
                                           state="readonly", width=32)
        self.schema_uni_box.pack(side="left", padx=(6, 12))
        self.schema_uni_box.bind("<<ComboboxSelected>>", lambda e: self._schema_render())

        ttk.Label(bar, text=t("schema.context")).pack(side="left")
        self.schema_ctx = tk.StringVar(value=t("schema.all_contexts"))
        self.schema_ctx_box = ttk.Combobox(bar, textvariable=self.schema_ctx,
                                           state="readonly", width=24)
        self.schema_ctx_box.pack(side="left", padx=(6, 12))
        self.schema_ctx_box.bind("<<ComboboxSelected>>", lambda e: self._schema_render())

        self.schema_cols = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, variable=self.schema_cols,
                        text=t("schema.show_cols"),
                        command=lambda: self._schema_render(True)
                        ).pack(side="left")

        ttk.Button(bar, text=t("schema.export"),
                   command=self._schema_export).pack(side="right")
        ttk.Button(bar, text=t("schema.autosort"),
                   command=lambda: self.schema_canvas.auto_sort()).pack(
            side="right", padx=(0, 6))
        for label, cmd in ((" ⌂ ", "fit"), (" − ", "out"), (" + ", "in")):
            ttk.Button(bar, text=label, width=3,
                       command=lambda c=cmd: self._schema_zoom(c)).pack(
                side="right", padx=(0, 4))

        split = ttk.PanedWindow(wrap, orient="horizontal")
        split.grid(row=1, column=0, sticky="nsew")

        cwrap = ttk.Frame(split)
        split.add(cwrap, weight=4)
        cwrap.rowconfigure(0, weight=1)
        cwrap.columnconfigure(0, weight=1)
        self.schema_canvas = SchemaCanvas(cwrap, on_select=self._schema_select)
        vs = ttk.Scrollbar(cwrap, orient="vertical", command=self.schema_canvas.yview)
        hs = ttk.Scrollbar(cwrap, orient="horizontal", command=self.schema_canvas.xview)
        self.schema_canvas.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        self.schema_canvas.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")
        hs.grid(row=1, column=0, sticky="ew")

        # Sağ: seçili tablonun tüm üst verisi ve kısıtları
        side = ttk.Frame(split, padding=(th.SP_3, 0, 0, 0))
        split.add(side, weight=1)
        side.rowconfigure(1, weight=1)
        side.columnconfigure(0, weight=1)
        self.schema_tbl_title = tk.StringVar(value=t("schema.pick_table"))
        ttk.Label(side, textvariable=self.schema_tbl_title,
                  font=th.f_head(12)).grid(row=0, column=0, sticky="w",
                                           pady=(0, th.SP_2))
        det = ttk.Treeview(side, columns=("v",), show="tree headings",
                           selectmode="browse")
        det.heading("#0", text=t("schema.field"))
        det.column("#0", width=170, stretch=True)
        det.heading("v", text=t("unidet.col_value"))
        det.column("v", width=150, stretch=True)
        det.tag_configure("grp", font=th.f_body(9, "bold"))
        dvs = ttk.Scrollbar(side, orient="vertical", command=det.yview)
        det.configure(yscrollcommand=dvs.set)
        det.grid(row=1, column=0, sticky="nsew")
        dvs.grid(row=1, column=1, sticky="ns")
        self.schema_det = det

        self.schema_info = ttk.Label(wrap, style="Muted.TLabel", justify="left",
                                     wraplength=1100)
        self.schema_info.grid(row=2, column=0, sticky="w", pady=(th.SP_2, 0))

    def _schema_universes(self) -> list:
        """Şeması çizilebilecek universe'ler (içeriği okunmuş olanlar)."""
        return [u for u in (getattr(self.result, "universe_defs", []) or [])
                if u.has_schema]

    def _refresh_schema_page(self):
        """Universe listesini tazeler; sayfa açıldığında ve analiz sonrası çağrılır."""
        if not hasattr(self, "schema_uni_box"):
            return
        adlar = [u.name for u in self._schema_universes()]
        self.schema_uni_box["values"] = adlar
        if adlar and self.schema_uni.get() not in adlar:
            self.schema_uni.set(adlar[0])
        if not adlar:
            self.schema_uni.set("")
        self._schema_render()

    def _schema_current(self):
        ad = self.schema_uni.get()
        return next((u for u in self._schema_universes() if u.name == ad), None)

    def _schema_render(self, keep_positions: bool = False):
        from .schema import build_graph

        uni = self._schema_current()
        ctxler = [t("schema.all_contexts")] + [
            c.get("name", "") for c in (uni.contexts or [])] if uni else \
            [t("schema.all_contexts")]
        self.schema_ctx_box["values"] = ctxler
        if self.schema_ctx.get() not in ctxler:
            self.schema_ctx.set(ctxler[0])
        secili_ctx = ("" if self.schema_ctx.get() == t("schema.all_contexts")
                      else self.schema_ctx.get())

        # keep_positions: yalnız görünüm değişiminde elle taşımalar korunur
        self.schema_canvas.render(uni, secili_ctx, self.schema_cols.get(),
                                  keep_positions=keep_positions)
        if not keep_positions:
            self.schema_canvas.zoom_fit()
        self._schema_select("")

        if uni is None:
            n_all = len(getattr(self.result, "universe_defs", []) or [])
            self.schema_info.config(
                text=t("schema.need_content") if n_all else t("uni.none"))
            return
        tables, joins = build_graph(uni)
        n_pk = sum(1 for ti in tables.values() if ti.get("primaryKey"))
        n_col = sum(len(ti.get("columns") or []) for ti in tables.values())
        parts = [f"🗃️ {len(tables)} {t('unidet.tables')}",
                 f"🔗 {len(joins)} join",
                 f"🔑 {n_pk} {t('schema.with_pk')}",
                 f"{n_col} {t('unidet.columns')}"]
        if uni.contexts:
            parts.append(f"★ {len(uni.contexts)} context")
        self.schema_info.config(text="   ·   ".join(parts))

    def _schema_zoom(self, what: str):
        c = self.schema_canvas
        {"in": c.zoom_in, "out": c.zoom_out, "fit": c.zoom_fit}[what]()

    def _schema_select(self, name: str):
        """Seçili tablonun tüm üst verisini ve kısıtlarını sağ panele döker."""
        det = self.schema_det
        det.delete(*det.get_children())
        uni = self._schema_current()
        if not name or uni is None:
            self.schema_tbl_title.set(t("schema.pick_table"))
            return
        ti = next((x for x in (uni.table_infos or []) if x.get("name") == name), None)
        if ti is None:
            return
        self.schema_tbl_title.set(name)

        genel = det.insert("", "end", text=t("schema.grp_table"), open=True,
                           values=("",), tags=("grp",))
        for etiket, deger in (
                (t("schema.kind"), ti.get("kind", "") or "—"),
                ("Owner", ti.get("owner", "") or "—"),
                ("Qualifier", ti.get("qualifier", "") or "—"),
                (t("unicol.desc"), ti.get("description", "") or "—"),
                (t("schema.alias_of"), ti.get("aliasOf", "") or "—"),
                (t("schema.pk"), ", ".join(ti.get("primaryKey") or []) or "—")):
            det.insert(genel, "end", text=etiket, values=(deger,))
        if ti.get("inherited"):
            det.insert(genel, "end", text="↗", values=(t("df.inherited"),))
        if ti.get("expression"):
            det.insert(genel, "end", text=t("schema.expression"),
                       values=(ti["expression"],))

        cols = ti.get("columns") or []
        kol = det.insert("", "end", values=("",), tags=("grp",), open=True,
                         text=f'{t("unidet.col_table")}  ({len(cols)})')
        for c in cols:
            bayrak = []
            if c.get("primaryKey"):
                bayrak.append("PK")
            if not c.get("nullable", True):
                bayrak.append("NOT NULL")
            if not c.get("visible", True):
                bayrak.append(t("schema.hidden"))
            if c.get("signed"):
                bayrak.append("signed")
            deger = str(c.get("dataType", "") or "")
            if bayrak:
                deger += "  [" + ", ".join(bayrak) + "]"
            det.insert(kol, "end",
                       text=("🔑 " if c.get("primaryKey") else "") + str(c.get("name", "")),
                       values=(deger,))

        ilgili = [j for j in (uni.joins or [])
                  if j.get("left") == name or j.get("right") == name]
        if ilgili:
            from .schema import cardinality_label
            jn = det.insert("", "end", values=("",), tags=("grp",), open=True,
                            text=f'{t("schema.joins")}  ({len(ilgili)})')
            for j in ilgili:
                digeri = j["right"] if j["left"] == name else j["left"]
                etiket = cardinality_label(j.get("cardinality", ""))
                if (j.get("outerType") or "").upper() not in ("", "NO_OUTER", "NONE"):
                    etiket += f'  ({j["outerType"]})'
                node = det.insert(jn, "end", text=f"{etiket}  {digeri}",
                                  values=(j.get("expression", ""),))
                if j.get("shortcut"):
                    det.insert(node, "end", text=t("schema.shortcut"), values=("",))

    def _schema_export(self):
        """Şemayı Mermaid metni olarak kaydeder (belgeye yapıştırılabilir)."""
        from .schema import to_mermaid

        uni = self._schema_current()
        if uni is None:
            messagebox.showinfo(t("app.title"), t("schema.need_content"))
            return
        ctx = ("" if self.schema_ctx.get() == t("schema.all_contexts")
               else self.schema_ctx.get())
        path = filedialog.asksaveasfilename(
            title=t("schema.export"), defaultextension=".mmd",
            filetypes=[("Mermaid", "*.mmd"), ("Markdown", "*.md"),
                       (t("dlg.all_files"), "*.*")],
            initialfile=f"{os.path.splitext(uni.name)[0]}_sema.mmd")
        if not path:
            return
        try:
            metin = to_mermaid(uni, ctx)
            if path.lower().endswith(".md"):
                metin = "```mermaid\n" + metin + "\n```\n"
            with open(path, "w", encoding="utf-8") as f:
                f.write(metin)
            self._set_status(f'{t("dlg.csv_saved")} {path}')
            messagebox.showinfo(t("app.title"), f'{t("dlg.csv_saved")}\n{path}')
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(t("app.title"), f'{t("dlg.csv_error")}\n{exc}')

    # ------------------------------- universe + şema dışa/içe aktarma
    #: Dışa aktarılan dosyanın biçim damgası — içe aktarırken doğrulanır.
    _UNI_FORMAT = "webi-inspector-universes"

    def _universes_export(self, path: str = ""):
        """Universe tanımlarını ve okunmuş şemayı tek dosyaya yazar (.wiuni).

        Amaç: içeriği CMS'e bağlanabilen bir makinede okuyup, bağlanamayan bir
        makinede yalnız GÖRÜNTÜLEMEK. Proje dosyasından farkı: rapor
        çözümlemesi taşınmaz, yalnız universe + şema bilgisi.
        """
        import json
        from ..parser.serialize import result_to_dict

        defs = list(getattr(self.result, "universe_defs", []) or [])
        if not defs:
            messagebox.showinfo(t("app.title"), t("uni.none"))
            return
        if not path:
            path = filedialog.asksaveasfilename(
                title=t("uni.export_all"), defaultextension=".wiuni",
                filetypes=[(t("uni.file_type"), "*.wiuni"), ("JSON", "*.json"),
                           (t("dlg.all_files"), "*.*")],
                initialfile="universe_sema.wiuni")
        if not path:
            return
        tam = result_to_dict(self.result)
        veri = {"format": self._UNI_FORMAT, "version": 1,
                "source": getattr(self.result, "source", ""),
                "connections": tam.get("connections", []),
                "universe_defs": tam.get("universe_defs", [])}
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(veri, f, ensure_ascii=False, indent=1)
            n_sema = sum(1 for u in defs if u.has_schema)
            self._set_status(t("dlg.csv_saved") + " " + path)
            messagebox.showinfo(
                t("app.title"),
                t("dlg.csv_saved") + "" + "\n" + "" + path + "" + "\n" + "" + "\n" + ""
                + str(len(defs)) + " universe  ·  " + str(n_sema) + " "
                + t("uni.with_schema"))
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(t("app.title"),
                                 t("dlg.csv_error") + "" + "\n" + "" + str(exc))

    def _universes_import(self):
        """`.wiuni` dosyasındaki universe/şema bilgisini yükleyip gösterir."""
        import json
        from ..parser.models import AnalysisResult
        from ..parser.serialize import dict_to_result

        path = filedialog.askopenfilename(
            title=t("uni.import"),
            filetypes=[(t("uni.file_type"), "*.wiuni"), ("JSON", "*.json"),
                       (t("dlg.all_files"), "*.*")])
        if not path:
            return False
        try:
            with open(path, encoding="utf-8") as f:
                veri = json.load(f)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(t("app.title"),
                                 t("uni.import_failed") + "" + "\n" + "" + str(exc))
            return False
        if veri.get("format") != self._UNI_FORMAT or "universe_defs" not in veri:
            messagebox.showerror(t("app.title"), t("uni.import_wrong"))
            return False

        gecici = dict_to_result({"source": veri.get("source", ""), "notes": [],
                                 "reports": [],
                                 "connections": veri.get("connections", []),
                                 "universe_defs": veri.get("universe_defs", [])})
        if self.result is None:
            self.result = AnalysisResult()
        # Var olanın üzerine yaz, yenisini ekle (CUID varsa onunla, yoksa adla)
        mevcut = {(u.cuid or u.name): u for u in self.result.universe_defs}
        eklenen = guncellenen = 0
        for u in gecici.universe_defs:
            k = u.cuid or u.name
            if k in mevcut:
                i = self.result.universe_defs.index(mevcut[k])
                self.result.universe_defs[i] = u
                guncellenen += 1
            else:
                self.result.universe_defs.append(u)
                eklenen += 1
        if not self.result.connections:
            self.result.connections = list(gecici.connections)

        self._refresh_universe_defs()
        self._refresh_schema_page()
        self._refresh_df_page()
        self.tab_impact.set_result(self.result)
        self._set_chrome(True)
        self.v_page.set("universes")
        self._show_selected_page()
        n_sema = sum(1 for u in gecici.universe_defs if u.has_schema)
        msg = (str(eklenen) + " " + t("uni.imported_new") + "  ·  "
               + str(guncellenen) + " " + t("uni.imported_upd") + "  ·  "
               + str(n_sema) + " " + t("uni.with_schema"))
        self._set_status(msg)
        messagebox.showinfo(t("app.title"), msg)
        return True

    # ------------------------------------------- Data Foundation (IDT kopyası)
    def _build_df_page(self, parent):
        """IDT'deki data foundation düzeninin birebir kopyası.

        Şema Diyagramı sayfasından farkı: orada yerleşim join grafiğinden
        ÜRETİLİR, burada `.unx` içindeki GERÇEK IDT konumları kullanılır.
        Master View ve adlandırılmış görünümler ayrı sekmelerde.
        """
        from .datafoundation import DataFoundationCanvas

        wrap = ttk.Frame(parent, padding=(th.SP_4, th.SP_3))
        wrap.pack(fill="both", expand=True)
        wrap.rowconfigure(2, weight=1)
        wrap.columnconfigure(0, weight=1)

        bar = ttk.Frame(wrap)
        bar.grid(row=0, column=0, sticky="ew", pady=(0, th.SP_2))
        ttk.Label(bar, text=t("schema.universe")).pack(side="left")
        self.df_uni = tk.StringVar()
        self.df_uni_box = ttk.Combobox(bar, textvariable=self.df_uni,
                                       state="readonly", width=34)
        self.df_uni_box.pack(side="left", padx=(6, 12))
        self.df_uni_box.bind("<<ComboboxSelected>>", lambda e: self._df_universe_changed())

        # Kolon gösterimi: IDT'de de tablolar tam/anahtar/kapalı görüntülenebilir
        ttk.Label(bar, text=t("df.columns")).pack(side="left")
        self._df_col_labels = (t("df.cols_all"), t("df.cols_keys"), t("df.cols_none"))
        self.df_colmode = tk.StringVar(value=self._df_col_labels[0])
        box = ttk.Combobox(bar, textvariable=self.df_colmode, state="readonly",
                           width=17, values=list(self._df_col_labels))
        box.pack(side="left", padx=(6, 12))
        box.bind("<<ComboboxSelected>>", lambda e: self._df_col_mode())
        self.df_col_box = box

        ttk.Button(bar, text=t("uni.import_btn"),
                   command=self._df_import).pack(side="right")
        ttk.Button(bar, text=t("df.export"),
                   command=self._df_export).pack(side="right", padx=(0, 6))
        ttk.Button(bar, text=t("schema.autosort"),
                   command=self._df_arrange).pack(side="right", padx=(0, 6))
        for label, cmd in ((" ⌂ ", "fit"), (" − ", "out"), (" + ", "in")):
            ttk.Button(bar, text=label, width=3,
                       command=lambda c=cmd: self._df_zoom(c)).pack(
                side="right", padx=(0, 4))
        self.df_info = ttk.Label(bar, style="Muted.TLabel")
        self.df_info.pack(side="left", padx=(12, 0))

        # Görünüm sekmeleri: Master View + adlandırılmış görünümler
        self.df_views = ttk.Notebook(wrap)
        self.df_views.grid(row=1, column=0, sticky="ew")
        self.df_views.bind("<<NotebookTabChanged>>", lambda e: self._df_view_changed())
        self._df_view_frames = []

        split = ttk.PanedWindow(wrap, orient="horizontal")
        split.grid(row=2, column=0, sticky="nsew")
        cw = ttk.Frame(split)
        split.add(cw, weight=4)
        cw.rowconfigure(0, weight=1)
        cw.columnconfigure(0, weight=1)
        self.df_canvas = DataFoundationCanvas(cw, on_select=self._df_select)
        vs = ttk.Scrollbar(cw, orient="vertical", command=self.df_canvas.yview)
        hs = ttk.Scrollbar(cw, orient="horizontal", command=self.df_canvas.xview)
        self.df_canvas.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        self.df_canvas.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")
        hs.grid(row=1, column=0, sticky="ew")

        side = ttk.Frame(split, padding=(th.SP_3, 0, 0, 0))
        split.add(side, weight=1)
        side.rowconfigure(1, weight=1)
        side.columnconfigure(0, weight=1)
        self.df_tbl_title = tk.StringVar(value=t("schema.pick_table"))
        ttk.Label(side, textvariable=self.df_tbl_title,
                  font=th.f_head(12)).grid(row=0, column=0, sticky="w",
                                           pady=(0, th.SP_2))
        det = ttk.Treeview(side, columns=("v",), show="tree headings",
                           selectmode="browse")
        det.heading("#0", text=t("schema.field"))
        det.column("#0", width=170, stretch=True)
        det.heading("v", text=t("unidet.col_value"))
        det.column("v", width=150, stretch=True)
        det.tag_configure("grp", font=th.f_body(9, "bold"))
        dvs = ttk.Scrollbar(side, orient="vertical", command=det.yview)
        det.configure(yscrollcommand=dvs.set)
        det.grid(row=1, column=0, sticky="nsew")
        dvs.grid(row=1, column=1, sticky="ns")
        self.df_det = det

    def _df_col_mode(self):
        """Açılır listedeki kolon kipini tuvale uygular."""
        from .datafoundation import MODE_ALL, MODE_KEYS, MODE_NONE

        i = (list(self._df_col_labels).index(self.df_colmode.get())
             if self.df_colmode.get() in self._df_col_labels else 0)
        self.df_canvas.set_column_mode((MODE_ALL, MODE_KEYS, MODE_NONE)[i])

    def _df_arrange(self):
        """Kutuları üst üste binmeyecek şekilde yeniden yerleştirir.

        IDT konumlarını KORUR: sıfırdan yerleşim kurmaz, yalnız çakışanları
        iter — böylece data foundation'ın tanıdık düzeni bozulmaz.
        """
        self.df_canvas.arrange()
        self.df_canvas.zoom_fit()

    def _df_export(self):
        """Data foundation'ı dosyaya yazar.

        Uzantıya göre iki biçim: `.wiuni` tüm universe + görünüm + konum
        bilgisini taşır (içe aktarılabilir), `.mmd`/`.md` ise yalnız o anki
        görünümün Mermaid ER diyagramıdır (belgeye yapıştırmak için).
        """
        from .schema import to_mermaid

        uni = self._df_current()
        if uni is None:
            messagebox.showinfo(t("app.title"), t("df.need_content"))
            return
        view = self._df_current_view() or {}
        path = filedialog.asksaveasfilename(
            title=t("df.export_title"), defaultextension=".wiuni",
            filetypes=[(t("uni.file_type"), "*.wiuni"), ("Mermaid", "*.mmd"),
                       ("Markdown", "*.md"), (t("dlg.all_files"), "*.*")],
            initialfile=f"{os.path.splitext(uni.name)[0]}_df.wiuni")
        if not path:
            return
        if not path.lower().endswith((".mmd", ".md")):
            self._universes_export(path)
            return
        try:
            adlar = {tv.get("name", "") for tv in (view.get("tables") or [])}
            metin = to_mermaid(uni, "", only=adlar)
            if path.lower().endswith(".md"):
                metin = "```mermaid\n" + metin + "\n```\n"
            with open(path, "w", encoding="utf-8") as f:
                f.write(metin)
            self._set_status(f'{t("dlg.csv_saved")} {path}')
            messagebox.showinfo(t("app.title"), f'{t("dlg.csv_saved")}\n{path}')
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(t("app.title"), f'{t("dlg.csv_error")}\n{exc}')

    def _df_import(self):
        """`.wiuni` dosyasını yükler ve Data Foundation sayfasında açar."""
        if self._universes_import():
            self.v_page.set("df")
            self._show_selected_page()

    def _df_universes(self) -> list:
        """IDT konumu taşıyan (yani görünümü olan) universe'ler."""
        return [u for u in (getattr(self.result, "universe_defs", []) or [])
                if u.has_views]

    def _refresh_df_page(self):
        if not hasattr(self, "df_uni_box"):
            return
        adlar = [u.name for u in self._df_universes()]
        self.df_uni_box["values"] = adlar
        if adlar and self.df_uni.get() not in adlar:
            self.df_uni.set(adlar[0])
        if not adlar:
            self.df_uni.set("")
        self._df_universe_changed()

    def _df_current(self):
        ad = self.df_uni.get()
        return next((u for u in self._df_universes() if u.name == ad), None)

    def _df_universe_changed(self):
        """Universe değişince görünüm sekmelerini yeniden kurar."""
        uni = self._df_current()
        for f in self._df_view_frames:
            self.df_views.forget(f)
        self._df_view_frames = []
        goruntuler = (uni.views or []) if uni else []
        for v in goruntuler:
            f = ttk.Frame(self.df_views)          # sekme yalnız etiket taşır
            ad = v.get("name") or t("df.master")
            if v.get("master"):
                ad = t("df.master") + (f" ({v['name']})" if v.get("name")
                                       and v["name"] != "Master" else "")
            self.df_views.add(f, text=f'  {ad}  ({len(v.get("tables") or [])})  ')
            self._df_view_frames.append(f)
        if goruntuler:
            self.df_views.select(0)
        self._df_view_changed()

    def _df_current_view(self):
        uni = self._df_current()
        if uni is None or not uni.views:
            return None
        try:
            i = self.df_views.index(self.df_views.select())
        except Exception:
            i = 0
        return uni.views[i] if 0 <= i < len(uni.views) else uni.views[0]

    def _df_view_changed(self):
        uni = self._df_current()
        view = self._df_current_view()
        self.df_canvas.render(uni, view)
        self.df_canvas.zoom_fit()
        self._df_select("")
        if uni is None:
            n = len(getattr(self.result, "universe_defs", []) or [])
            self.df_info.config(text=t("df.need_content") if n else t("uni.none"))
            return
        st = uni.df_settings or {}
        parts = [f'🗃️ {len(view.get("tables") or []) if view else 0} {t("unidet.tables")}',
                 f'🔗 {len(self.df_canvas._joins)} join',
                 f'👁 {len(uni.views)} {t("df.views")}']
        if st.get("cartesian"):
            parts.append(t("df.cartesian"))
        if st.get("multiSql"):
            parts.append(t("df.multisql"))
        if view and view.get("description"):
            parts.append(view["description"])
        self.df_info.config(text="   ·   ".join(parts))

    def _df_zoom(self, what: str):
        c = self.df_canvas
        {"in": c.zoom_in, "out": c.zoom_out, "fit": c.zoom_fit}[what]()

    def _df_select(self, name: str):
        """Seçili tablonun ayrıntısını sağ panele döker (şema sayfasıyla aynı)."""
        det = self.df_det
        det.delete(*det.get_children())
        uni = self._df_current()
        if not name or uni is None:
            self.df_tbl_title.set(t("schema.pick_table"))
            return
        ti = next((x for x in (uni.table_infos or []) if x.get("name") == name), None)
        self.df_tbl_title.set(name)
        if ti is None:
            det.insert("", "end", text=t("df.no_def"), values=("",))
            return
        g = det.insert("", "end", text=t("schema.grp_table"), open=True,
                       values=("",), tags=("grp",))
        for etiket, deger in ((t("schema.kind"), ti.get("kind", "") or "—"),
                              ("Owner", ti.get("owner", "") or "—"),
                              ("Qualifier", ti.get("qualifier", "") or "—"),
                              (t("unicol.desc"), ti.get("description", "") or "—"),
                              (t("schema.alias_of"), ti.get("aliasOf", "") or "—"),
                              (t("schema.pk"),
                               ", ".join(ti.get("primaryKey") or []) or "—")):
            det.insert(g, "end", text=etiket, values=(deger,))
        if ti.get("inherited"):
            det.insert(g, "end", text="↗", values=(t("df.inherited"),))
        if ti.get("expression"):
            det.insert(g, "end", text=t("schema.expression"), values=(ti["expression"],))

        cols = ti.get("columns") or []
        k = det.insert("", "end", values=("",), tags=("grp",), open=True,
                       text=f'{t("unidet.col_table")}  ({len(cols)})')
        for c in cols:
            bayrak = []
            if c.get("primaryKey"):
                bayrak.append("PK")
            if not c.get("nullable", True):
                bayrak.append("NOT NULL")
            if c.get("calculated"):
                bayrak.append(t("df.calculated"))
            if not c.get("visible", True):
                bayrak.append(t("schema.hidden"))
            deger = str(c.get("dataType", "") or "")
            if bayrak:
                deger += "  [" + ", ".join(bayrak) + "]"
            node = det.insert(k, "end",
                              text=("🔑 " if c.get("primaryKey") else "")
                                   + str(c.get("name", "")),
                              values=(deger,))
            if c.get("expression"):
                det.insert(node, "end", text="ƒ", values=(c["expression"],))

        ilgili = [j for j in (uni.joins or [])
                  if j.get("left") == name or j.get("right") == name]
        if ilgili:
            from .schema import cardinality_label
            jn = det.insert("", "end", values=("",), tags=("grp",), open=True,
                            text=f'{t("schema.joins")}  ({len(ilgili)})')
            for j in ilgili:
                digeri = j["right"] if j["left"] == name else j["left"]
                et = cardinality_label(j.get("cardinality", ""))
                if (j.get("outerType") or "").upper() not in ("", "NO_OUTER", "NONE"):
                    et += f'  ({j["outerType"]})'
                det.insert(jn, "end", text=f"{et}  {digeri}",
                           values=(j.get("expression", ""),))

    # ------------------------------------------------------ bağlantı sayfası
    @staticmethod
    def _cms_mod():
        from ..parser import cms_download as cms
        return cms


    def _build_conn_page(self, parent):
        """CMS bağlantılarının TEK kaynağı — birden çok kayıt tutulur.

        Sunucu/kullanıcı/kimlik türü kalıcı ayarlarda bir LİSTE olarak durur;
        hem CMS indirme sihirbazı hem universe okuma penceresi buradan okur.
        Parola diske yazılmaz — istenirse yalnız oturum belleğinde, bağlantı
        başına tutulur. Yani her seferinde SADECE parola sorulur.
        """
        from . import connection as conn

        wrap = ttk.Frame(parent, padding=(th.SP_6, th.SP_4))
        wrap.pack(fill="both", expand=True)
        ttk.Label(wrap, text=t("conn.title"), font=th.f_head(14)).pack(anchor="w")
        ttk.Label(wrap, style="Muted.TLabel", justify="left", wraplength=760,
                  text=t("conn.hint")).pack(anchor="w", pady=(4, th.SP_4))

        # --- kayıtlı bağlantı seçici ---
        pick = ttk.Frame(wrap)
        pick.pack(fill="x", pady=(0, th.SP_3))
        ttk.Label(pick, text=t("conn.saved_list"),
                  font=th.f_body(10, "bold")).pack(side="left")
        self.conn_pick = tk.StringVar()
        self.conn_pick_box = ttk.Combobox(pick, textvariable=self.conn_pick,
                                          state="readonly", width=46)
        self.conn_pick_box.pack(side="left", padx=(8, 6))
        self.conn_pick_box.bind("<<ComboboxSelected>>",
                                lambda e: self._conn_pick_changed())
        ttk.Button(pick, text=t("conn.new"), command=self._conn_new).pack(side="left")
        ttk.Button(pick, text=t("conn.delete"),
                   command=self._conn_delete).pack(side="left", padx=(6, 0))

        cur = conn.load()
        form = ttk.Frame(wrap)
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)
        self.conn_host = tk.StringVar(value=cur["host"])
        self.conn_user = tk.StringVar(value=cur["user"])
        self.conn_pass = tk.StringVar(value=cur["password"])
        self.conn_auth = tk.StringVar(value=cur["auth"])
        rows = ((t("cms.host"), self.conn_host, False),
                (t("cms.user"), self.conn_user, False),
                (t("cms.password"), self.conn_pass, True))
        for r, (lbl, var, secret) in enumerate(rows):
            ttk.Label(form, text=lbl).grid(row=r, column=0, sticky="w", pady=4)
            ttk.Entry(form, textvariable=var, width=46,
                      show="\u2022" if secret else "").grid(
                row=r, column=1, sticky="w", padx=(10, 0), pady=4)
        ttk.Label(form, text=t("cms.auth")).grid(row=3, column=0, sticky="w", pady=4)
        ttk.Combobox(form, textvariable=self.conn_auth, state="readonly", width=20,
                     values=self._cms_mod().AUTH_TYPES).grid(
            row=3, column=1, sticky="w", padx=(10, 0), pady=4)

        self.conn_remember = tk.BooleanVar(value=conn.has_password())
        ttk.Checkbutton(wrap, variable=self.conn_remember,
                        text=t("conn.remember_pass")).pack(anchor="w",
                                                           pady=(th.SP_3, 0))
        btns = ttk.Frame(wrap)
        btns.pack(anchor="w", pady=(th.SP_4, 0))
        ttk.Button(btns, text=t("common.save"), style="Accent.TButton",
                   command=self._conn_save).pack(side="left")
        self.conn_test_btn = ttk.Button(btns, text=t("conn.test"),
                                        command=self._conn_test)
        self.conn_test_btn.pack(side="left", padx=(th.SP_2, 0))
        self.conn_status = ttk.Label(wrap, style="Muted.TLabel", justify="left",
                                     wraplength=760)
        self.conn_status.pack(anchor="w", pady=(th.SP_3, 0))
        self._conn_refresh_list()

    def _conn_refresh_list(self):
        """Açılır listeyi ve durum satırını tazeler."""
        from . import connection as conn

        conns = conn.list_all()
        self._conn_items = conns
        self.conn_pick_box["values"] = [conn.label(c) for c in conns]
        aktif = conn.last()
        self.conn_pick.set(conn.label(aktif) if aktif else "")
        self._conn_refresh_status()

    def _conn_refresh_status(self):
        from . import connection as conn

        n = len(conn.list_all())
        s = conn.summary()
        txt = (t("conn.saved") + "  " + s + "   (" + str(n) + " "
               + t("conn.count") + ")") if s else t("conn.none")
        if conn.has_password():
            txt += "\n" + t("conn.pass_kept")
        self.conn_status.config(text=txt)

    def _conn_pick_changed(self):
        """Listeden bağlantı seçilince alanları doldurur; parola oturumdan gelir."""
        from . import connection as conn

        idx = self.conn_pick_box.current()
        if idx < 0 or idx >= len(getattr(self, "_conn_items", [])):
            return
        c = self._conn_items[idx]
        self.conn_host.set(c.get("host", ""))
        self.conn_user.set(c.get("user", ""))
        self.conn_auth.set(c.get("auth") or self._cms_mod().AUTH_TYPES[0])
        self.conn_pass.set(conn.password_for(c))
        self.conn_remember.set(conn.has_password(c))
        conn.set_last(c)
        self._sync_cms_fields()
        self._conn_refresh_status()

    def _conn_new(self):
        """Alanları boşaltır — yeni bir bağlantı girmek için."""
        self.conn_host.set("")
        self.conn_user.set("")
        self.conn_pass.set("")
        self.conn_auth.set(self._cms_mod().AUTH_TYPES[0])
        self.conn_remember.set(False)
        self.conn_pick.set("")

    def _conn_delete(self):
        from . import connection as conn

        idx = self.conn_pick_box.current()
        if idx < 0 or idx >= len(getattr(self, "_conn_items", [])):
            return
        c = self._conn_items[idx]
        if not messagebox.askyesno(
                t("app.title"), t("conn.delete_confirm") + "\n\n" + conn.label(c)):
            return
        conn.remove(c)
        self._conn_new()
        self._conn_refresh_list()

    def _sync_cms_fields(self):
        """CMS sihirbazındaki alanlar da aynı bilgiyi göstersin."""
        for var, val in ((getattr(self, "cms_host", None), self.conn_host.get()),
                         (getattr(self, "cms_user", None), self.conn_user.get()),
                         (getattr(self, "cms_auth", None), self.conn_auth.get())):
            if var is not None:
                var.set(val)

    def _conn_save(self):
        from . import connection as conn

        host = self.conn_host.get().strip()
        if not host:
            messagebox.showinfo(t("app.title"), t("cms.need_host_user"))
            return
        c = conn.add(host, self.conn_user.get(), self.conn_auth.get())
        if self.conn_remember.get():
            conn.remember_password(self.conn_pass.get(), c)
        else:
            conn.forget_password(c)
        self._sync_cms_fields()
        self._conn_refresh_list()
        self._set_status(t("cms.save_conn_ok"))

    def _conn_test(self):
        from ..parser import cms_download as cms

        host, user = self.conn_host.get().strip(), self.conn_user.get().strip()
        if not host or not user:
            messagebox.showinfo(t("app.title"), t("cms.need_host_user"))
            return
        self.conn_test_btn.config(state="disabled", text=t("conn.testing"))
        pwd, auth = self.conn_pass.get(), self.conn_auth.get()

        def work():
            ok, msg = cms.test_connection(host, user, pwd, auth)
            self.master.after(0, lambda: self._conn_test_done(ok, msg))

        threading.Thread(target=work, daemon=True).start()

    def _conn_test_done(self, ok: bool, msg: str):
        self.conn_test_btn.config(state="normal", text=t("conn.test"))
        self.conn_status.config(text=msg)
        if ok:
            messagebox.showinfo(t("app.title"), msg)
        else:
            messagebox.showerror(t("app.title"), msg)

    def _subpage_frame(self, key: str):
        return {"objects": self.tab_all, "tree": self.tab_tree,
                "universe": self.tab_uni,
                "universes": self.tab_unidefs,
                "schema": self.tab_schema,
                "df": self.tab_df,
                "impact": self.tab_impact}.get(key, self.tab_all)

    def _show_selected_page(self):
        """Seçilen sayfaya (ve gerekirse alt sekmeye) geçer."""
        key = self.v_page.get()
        if hasattr(self, "sidebar"):
            self.sidebar.set_active(key)
        try:
            if key in ("objects", "tree", "universe", "universes", "schema",
                       "df", "impact"):
                self.notebook.select(self.page_analysis)
                self.sub_nb.select(self._subpage_frame(key))
            else:
                self.notebook.select(self._page_frame(key))
        except Exception:
            pass

    def _on_page_changed(self, _event=None):
        """Ana sayfa değişince filtre çubuğunu yalnız Analiz sayfasında gösterir."""
        try:
            cur = self.notebook.select()
            frame = self.notebook.nametowidget(cur) if cur else None
        except Exception:
            return
        if frame is self.page_analysis:
            self._set_filterbar(True)
            self._on_subpage_changed()
        else:
            for key in ("home", "conn", "cms", "restore", "notes"):
                if frame is self._page_frame(key):
                    if self.v_page.get() != key:
                        self.v_page.set(key)
                    break
            self._set_filterbar(False)
        self._update_page_head(frame)

    def _update_page_head(self, frame=None):
        """Sayfa başlığını yazar; Ana Sayfa'dayken 'Ana Sayfa' butonunu gizler."""
        titles = {"home": "", "analysis": t("page.analysis"),
                  "universes": t("page.universes"), "conn": t("page.conn"),
                  "cms": t("page.cms"), "restore": t("page.restore"),
                  "notes": t("page.notes")}
        key = "analysis" if frame is self.page_analysis else self.v_page.get()
        if key in ("objects", "tree", "universe", "universes", "schema", "df"):
            key = "analysis"
        self.page_title.set(titles.get(key, ""))
        on_home = (key == "home")
        if on_home and self.home_btn.winfo_manager():
            self.home_btn.pack_forget()
        elif not on_home and not self.home_btn.winfo_manager():
            self.home_btn.pack(side="right")

    def _on_subpage_changed(self, _event=None):
        """Analiz alt sekmesi değişince View menüsündeki işareti eşitler.

        Yalnızca Analiz sayfası etkinken çalışır; aksi halde alt notebook'un
        açılışta tetiklenen olayı Ana Sayfa/CMS seçimini ezerdi.
        """
        try:
            if self.notebook.nametowidget(
                    self.notebook.select()) is not self.page_analysis:
                return
            cur = self.sub_nb.select()
            frame = self.sub_nb.nametowidget(cur) if cur else None
        except Exception:
            return
        for key in ("objects", "tree", "universe", "universes", "schema",
                    "df", "impact"):
            if frame is self._subpage_frame(key):
                if self.v_page.get() != key:
                    self.v_page.set(key)
                if key == "impact":
                    # Hedef listesi indeksi gerektirir; sayfa görünür
                    # olduğunda kurulsun, analiz her bittiğinde değil.
                    self.tab_impact.refresh()
                break

    def _set_filterbar(self, on: bool):
        """Filtre çubuğunu (Filtre/Temizle) gösterir-gizler."""
        if on and not self.filter_ctrl.winfo_manager():
            self.filter_ctrl.pack(fill="x", before=self.notebook)
        elif not on:
            if self._filters_visible:          # açık paneli de kapat
                self._toggle_filters()
                self.v_show_filters.set(False)
            self.filter_ctrl.pack_forget()

    def _apply_filter_visibility(self):
        if self.v_page.get() not in self._ANALYSIS_PAGES:
            self.v_show_filters.set(False)
            return
        if self.v_show_filters.get() != self._filters_visible:
            self._toggle_filters()

    def _show_analysis(self):
        """Analiz görünümü: üst araç çubuğu + özet açık, Tüm Nesneler sayfası."""
        self._set_chrome(True)
        self.v_page.set("objects")
        self._show_selected_page()

    def _show_cms_only(self):
        """Yalnız CMS indirme: araç çubuğu, özet ve filtre alanı gizli."""
        self._set_chrome(False)
        self.v_page.set("cms")
        self._show_selected_page()

    def _toggle_chrome(self):
        """Kullanıcı isteğiyle üst paneli katlar/açar ve tercihi saklar."""
        self._chrome_collapsed = not getattr(self, "_chrome_collapsed", False)
        from ..parser import settings as _st
        data = _st.load()
        data["ui_chrome_collapsed"] = "1" if self._chrome_collapsed else ""
        _st.save(data)
        self._set_chrome(True)          # analiz sayfasındayız; tercihi uygula

    def _sync_chrome_btn(self):
        if hasattr(self, "chrome_btn"):
            self.chrome_btn.config(
                text=t("chrome.show") if getattr(self, "_chrome_collapsed", False)
                else t("chrome.hide"))

    def _set_chrome(self, on: bool):
        """Analize ait üst araç çubuğu ve özet şeridini gösterir-gizler.

        `on=False` CMS-only kip içindir. `on=True` iken kullanıcının katlama
        tercihi (`_chrome_collapsed`) uygulanır — yani "göster" demek
        "kullanıcı ne istediyse onu göster" demektir.
        """
        self._sync_chrome_btn()
        if on and getattr(self, "_chrome_collapsed", False):
            # Sayfa başlığı da katlanır: hangi sayfada olduğumuz zaten sol
            # gezinmede işaretli, bu şerit ~50 piksel boşa gidiyor.
            for w in (self.toolbar, self.summary_wrap, self.page_head):
                try:
                    w.pack_forget()
                except Exception:
                    pass
            return
        if on:
            # notebook her zaman paketli olduğundan güvenli referanstır
            for w in (self.toolbar, self.summary_wrap, self.page_head):
                if not w.winfo_manager():
                    w.pack(fill="x", before=self.notebook)
        else:
            for w in (self.toolbar, self.summary_wrap):
                try:
                    w.pack_forget()
                except Exception:
                    pass
            self._set_filterbar(False)

    # -------------------------------------------------------- Universe sayfası
    # (anahtar, başlık çeviri anahtarı, genişlik)
    UNI_COLUMNS = [
        ("name", "unicol.name", 230),
        ("folder", "unicol.folder", 250),
        ("connections", "unicol.connections", 130),
        ("data_foundation", "unicol.df", 180),
        ("owner", "unicol.owner", 120),
        ("updated", "unicol.updated", 120),
        ("size", "unicol.size", 90),
        ("cuid", "unicol.cuid", 200),
    ]

    def _build_universe_tab(self, parent):
        """Universe sayfası — solda gezinme listesi, sağda sekmeli detay.

        Düzen WebI sayfalarıyla aynı mantıkta: bölmeler sürüklenerek
        genişletilebilir, her bölümün kendi arama kutusu var. Nesneler tek bir
        dar şeride sıkışmasın diye liste SOLA alındı; böylece nesne ağacı
        sayfanın tüm yüksekliğini kullanıyor.
        """
        wrap = ttk.Frame(parent, padding=(10, 8))
        wrap.pack(fill="both", expand=True)
        wrap.rowconfigure(1, weight=1)
        wrap.columnconfigure(0, weight=1)

        head = ttk.Frame(wrap)
        head.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.uni_summary = tk.StringVar(value="")
        ttk.Label(head, textvariable=self.uni_summary,
                  font=th.f_head(14)).pack(side="left")
        ttk.Button(head, text=t("uni.export"),
                   command=self._export_universes).pack(side="right")
        ttk.Button(head, text=t("uni.import_btn"),
                   command=self._universes_import).pack(
            side="right", padx=(0, 6))
        ttk.Button(head, text=t("uni.export_btn"),
                   command=self._universes_export).pack(
            side="right", padx=(0, 6))
        self.uni_read_btn = ttk.Button(head, text=t("uni.read_content"),
                                       style="Accent.TButton",
                                       command=self._read_universe_content)
        self.uni_read_btn.pack(side="right", padx=(0, 6))
        # Sol listeyi katla: tablo/nesne ağacına sayfanın TAM genişliği kalsın.
        self.uni_list_btn = ttk.Button(head, command=self._toggle_uni_list)
        self.uni_list_btn.pack(side="right", padx=(0, 6))

        split = self.uni_split = ttk.PanedWindow(wrap, orient="horizontal")
        split.grid(row=1, column=0, sticky="nsew")

        # ---------------- sol: universe gezinme listesi ----------------
        left = self.uni_left = ttk.Frame(split, padding=(0, 0, 6, 0))
        split.add(left, weight=1)
        left.rowconfigure(2, weight=1)
        left.columnconfigure(0, weight=1)

        ttk.Label(left, text=t("uni.list_title"),
                  font=th.f_body(10, "bold")).grid(row=0, column=0,
                                                      sticky="w", columnspan=2)
        self.uni_search = tk.StringVar()
        self.uni_search.trace_add("write", lambda *_: self._refresh_universe_defs())
        se = ttk.Entry(left, textvariable=self.uni_search)
        se.grid(row=1, column=0, sticky="ew", columnspan=2, pady=(3, 5))
        self._placeholder(se, t("uni.search_ph"))

        nav = ttk.Treeview(left, columns=("n",), show="tree headings",
                           selectmode="browse")
        nav.heading("#0", text=t("unicol.name"))
        nav.column("#0", width=210, stretch=True)
        nav.heading("n", text=t("uni.objcount"))
        nav.column("n", width=70, anchor="e", stretch=False)
        nav.tag_configure("hascontent", foreground=th.ACCENT_700)
        nvs = ttk.Scrollbar(left, orient="vertical", command=nav.yview)
        nav.configure(yscrollcommand=nvs.set)
        nav.grid(row=2, column=0, sticky="nsew")
        nvs.grid(row=2, column=1, sticky="ns")
        nav.bind("<<TreeviewSelect>>", self._on_universe_select)
        self.uni_nav = nav

        # ---------------- sağ: seçili universe'ün detayı ----------------
        right = ttk.Frame(split)
        split.add(right, weight=3)
        self._build_universe_detail(right)

        self._uni_sort_key = None
        self._uni_sort_rev = False
        self._uni_list_hidden = False
        self._sync_uni_list_btn()

    def _sync_uni_list_btn(self):
        self.uni_list_btn.config(
            text=t("uni.show_list") if self._uni_list_hidden else t("uni.hide_list"))

    def _toggle_uni_list(self):
        """Soldaki universe listesini katlar/açar (detaya tam genişlik)."""
        self._uni_list_hidden = not self._uni_list_hidden
        if self._uni_list_hidden:
            self.uni_split.forget(self.uni_left)
        else:
            self.uni_split.insert(0, self.uni_left, weight=1)
        self._sync_uni_list_btn()

    def _placeholder(self, entry: ttk.Entry, text: str):
        """Boş arama kutusuna soluk ipucu yazar (odaklanınca kaybolur)."""
        def show():
            if not entry.get():
                entry.insert(0, text)
                entry.configure(foreground=th.NEUTRAL_500)

        def on_in(_e):
            if entry.get() == text:
                entry.delete(0, "end")
                entry.configure(foreground="")

        def on_out(_e):
            show()

        entry.bind("<FocusIn>", on_in)
        entry.bind("<FocusOut>", on_out)
        show()

    def _uni_search_term(self) -> str:
        """Arama kutusundaki gerçek terim (ipucu metni sayılmaz)."""
        term = (self.uni_search.get() or "").strip()
        return "" if term == t("uni.search_ph") else term.lower()

    def _build_universe_list_tab(self, parent):
        """'Liste' sekmesi — tüm universe'ler, sıralanabilir tam tablo."""
        body = ttk.Frame(parent, padding=(6, 6))
        body.pack(fill="both", expand=True)
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        keys = [c[0] for c in self.UNI_COLUMNS]
        tv = ttk.Treeview(body, columns=keys, show="headings", selectmode="browse")
        for key, tkey, w in self.UNI_COLUMNS:
            tv.heading(key, text=t(tkey),
                       command=lambda k=key: self._sort_universes(k))
            tv.column(key, width=w, anchor="e" if key == "size" else "w",
                      stretch=(key in ("folder", "name")))
        tv.tag_configure("odd", background=th.NEUTRAL_100)
        vs = ttk.Scrollbar(body, orient="vertical", command=tv.yview)
        hs = ttk.Scrollbar(body, orient="horizontal", command=tv.xview)
        tv.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        tv.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")
        hs.grid(row=1, column=0, sticky="ew")
        tv.bind("<<TreeviewSelect>>", self._on_universe_select)
        self.uni_table = tv

    # --- seçili universe'ün içeriği: nesneler + tablolar --------------------
    _KIND_ICON = {
        "Dimension": "🔷", "Measure": "📊", "Attribute": "🏷️",
        "Filter": "🔻", "Folder": "📁",
    }

    def _build_universe_detail(self, parent):
        """Seçili universe'ün detayı — Bilgi / Nesneler / Tablolar / Liste."""
        wrap = ttk.Frame(parent)
        wrap.pack(fill="both", expand=True)

        bar = ttk.Frame(wrap)
        bar.pack(fill="x", pady=(0, 4))
        self.unidet_title = tk.StringVar(value=t("unidet.pick"))
        ttk.Label(bar, textvariable=self.unidet_title,
                  font=th.f_head(16)).pack(side="left")
        self.unidet_count = tk.StringVar(value="")
        ttk.Label(bar, textvariable=self.unidet_count,
                  style="Muted.TLabel").pack(side="left", padx=(12, 0))

        nb = ttk.Notebook(wrap)
        nb.pack(fill="both", expand=True)

        # --- 1) Bilgi: seçili universe'ün üst verileri -------------------
        f_info = ttk.Frame(nb, padding=(10, 10))
        nb.add(f_info, text=t("unidet.tab_info"))
        info = ttk.Treeview(f_info, columns=("v",), show="tree headings",
                            selectmode="browse", height=12)
        info.heading("#0", text=t("unidet.col_field"))
        info.column("#0", width=190, stretch=False)
        info.heading("v", text=t("unidet.col_value"))
        info.column("v", width=560, stretch=True)
        iv = ttk.Scrollbar(f_info, orient="vertical", command=info.yview)
        info.configure(yscrollcommand=iv.set)
        f_info.rowconfigure(0, weight=1)
        f_info.columnconfigure(0, weight=1)
        info.grid(row=0, column=0, sticky="nsew")
        iv.grid(row=0, column=1, sticky="ns")
        self.unidet_info = info

        # --- 2) Nesneler: klasör ağacı → dimension/measure/attribute/filter
        f_obj = ttk.Frame(nb, padding=(6, 6))
        nb.add(f_obj, text=t("unidet.tab_objects"))
        f_obj.rowconfigure(1, weight=1)
        f_obj.columnconfigure(0, weight=1)

        obar = ttk.Frame(f_obj)
        obar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 5))
        ttk.Label(obar, text=t("unidet.find")).pack(side="left")
        self.unidet_filter = tk.StringVar()
        self.unidet_filter.trace_add(
            "write", lambda *_: self._show_universe_detail(
                self._selected_universe(), keep_tab=True))
        ttk.Entry(obar, textvariable=self.unidet_filter, width=28).pack(
            side="left", padx=(6, 12))
        self.v_kind_filter = tk.StringVar(value="all")
        ttk.Combobox(obar, textvariable=self.v_kind_filter, state="readonly",
                     width=14,
                     values=("all", "Dimension", "Measure", "Attribute", "Filter")
                     ).pack(side="left")
        self.v_kind_filter.trace_add(
            "write", lambda *_: self._show_universe_detail(
                self._selected_universe(), keep_tab=True))
        ttk.Button(obar, text=t("tree.collapse_all"),
                   command=lambda: self._unidet_expand(False)).pack(side="right")
        ttk.Button(obar, text=t("tree.expand_all"),
                   command=lambda: self._unidet_expand(True)).pack(
            side="right", padx=(0, 4))

        tv = ttk.Treeview(f_obj, columns=("kind", "dtype", "aggr", "flags", "sql"),
                          show="tree headings")
        tv.heading("#0", text=t("unidet.col_object"))
        tv.column("#0", width=280, minwidth=160, stretch=True)
        for key, tkey, w, mn in (("kind", "unidet.col_kind", 95, 70),
                                 ("dtype", "unidet.col_dtype", 90, 60),
                                 ("aggr", "unidet.col_aggr", 90, 60),
                                 ("flags", "unidet.col_flags", 150, 80),
                                 ("sql", "unidet.col_sql", 360, 120)):
            tv.heading(key, text=t(tkey))
            tv.column(key, width=w, minwidth=mn, stretch=(key == "sql"))
        tv.tag_configure("folder", font=th.f_body(10, "bold"))
        vs = ttk.Scrollbar(f_obj, orient="vertical", command=tv.yview)
        hs = ttk.Scrollbar(f_obj, orient="horizontal", command=tv.xview)
        tv.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        tv.grid(row=1, column=0, sticky="nsew")
        vs.grid(row=1, column=1, sticky="ns")
        hs.grid(row=2, column=0, sticky="ew")
        self.unidet_obj = tv

        # --- 3) Tablolar: data foundation tabloları → kolonlar ------------
        f_tbl = ttk.Frame(nb, padding=(6, 6))
        nb.add(f_tbl, text=t("unidet.tab_tables"))
        f_tbl.rowconfigure(0, weight=1)
        f_tbl.columnconfigure(0, weight=1)
        tt = ttk.Treeview(f_tbl, columns=("dtype",), show="tree headings")
        tt.heading("#0", text=t("unidet.col_table"))
        tt.column("#0", width=420, minwidth=200, stretch=True)
        tt.heading("dtype", text=t("unidet.col_dtype"))
        tt.column("dtype", width=140, minwidth=80, stretch=False)
        tt.tag_configure("folder", font=th.f_body(10, "bold"))
        vs2 = ttk.Scrollbar(f_tbl, orient="vertical", command=tt.yview)
        tt.configure(yscrollcommand=vs2.set)
        tt.grid(row=0, column=0, sticky="nsew")
        vs2.grid(row=0, column=1, sticky="ns")
        self.unidet_tbl = tt

        # --- 4) Liste: tüm universe'ler, sıralanabilir tam tablo ----------
        f_list = ttk.Frame(nb)
        nb.add(f_list, text=t("unidet.tab_list"))
        self._build_universe_list_tab(f_list)

        self.unidet_nb = nb

    def _unidet_expand(self, opened: bool):
        for tv in (getattr(self, "unidet_obj", None),
                   getattr(self, "unidet_tbl", None)):
            if tv is None:
                continue
            stack = list(tv.get_children(""))
            while stack:
                node = stack.pop()
                tv.item(node, open=opened)
                stack.extend(tv.get_children(node))

    def _selected_universe(self):
        """Seçili satıra karşılık gelen UniverseInfo (sol liste ya da tablo)."""
        cuid = name = ""
        nav = getattr(self, "uni_nav", None)
        if nav is not None and nav.selection():
            item = nav.selection()[0]
            cuid = getattr(self, "_uni_nav_cuid", {}).get(item, "")
            name = nav.item(item, "text").strip()
        if not cuid and not name:
            tv = getattr(self, "uni_table", None)
            if tv is None or not tv.selection():
                return None
            row = tv.selection()[0]
            cuid, name = tv.set(row, "cuid"), tv.set(row, "name")
        for u in getattr(self.result, "universe_defs", []) or []:
            if (cuid and u.cuid == cuid) or (not cuid and u.name == name):
                return u
        return None

    def _on_universe_select(self, _event=None):
        self._show_universe_detail(self._selected_universe())

    def _unidet_term(self) -> str:
        return (getattr(self, "unidet_filter", tk.StringVar()).get() or "").strip().lower()

    def _show_universe_detail(self, uni, keep_tab: bool = False):
        """Seçili universe'ün bilgi/nesne/tablo sekmelerini doldurur.

        `keep_tab` yalnızca arama kutusu değiştiğinde True gelir; o durumda
        kullanıcının bulunduğu sekme değiştirilmez.
        """
        tv = getattr(self, "unidet_obj", None)
        tt = getattr(self, "unidet_tbl", None)
        inf = getattr(self, "unidet_info", None)
        if tv is None or tt is None or inf is None:
            return
        tv.delete(*tv.get_children())
        tt.delete(*tt.get_children())
        inf.delete(*inf.get_children())
        if uni is None:
            self.unidet_title.set(t("unidet.pick"))
            self.unidet_count.set("")
            return
        self.unidet_title.set(uni.name)

        # --- Bilgi sekmesi ------------------------------------------------
        rows = [
            (t("unicol.name"), uni.name),
            (t("unicol.folder"), uni.folder or "—"),
            (t("unicol.connections"), ", ".join(uni.connections) or "—"),
            (t("unicol.df"), uni.data_foundation or "—"),
            (t("unicol.owner"), uni.owner or "—"),
            (t("unicol.updated"), uni.updated or "—"),
            (t("unicol.size"), f"{uni.size:,} B"),
            (t("unicol.cuid"), uni.cuid or "—"),
            (t("unicol.desc"), uni.description or "—"),
            (t("unidet.status"),
             t("unidet.status_read") if uni.has_content
             else (uni.content_error or t("unidet.status_locked"))),
        ]
        for k, v in rows:
            inf.insert("", "end", text=k, values=(v,))
        self._fill_universe_extras(inf, uni)

        if not uni.has_content:
            reason = uni.content_error or t("unidet.locked")
            tv.insert("", "end", text="🔒  " + reason, values=("", "", "", "", ""))
            tt.insert("", "end", text="🔒  " + reason, values=("",))
            self.unidet_count.set(t("unidet.no_content"))
            return

        term = self._unidet_term()
        want_kind = getattr(self, "v_kind_filter", tk.StringVar(value="all")).get()

        # Nesneler: "A/B/C" klasör yollarını gerçek ağaca çevir.
        # Klasör düğümü ancak altına gerçekten bir nesne düşerse açılır —
        # aksi hâlde arama sonucunda bomboş klasörler kalırdı.
        nodes: dict[str, str] = {"": ""}

        def folder_node(path: str) -> str:
            if path in nodes:
                return nodes[path]
            parent, _, leaf = path.rpartition("/")
            nid = tv.insert(folder_node(parent), "end", text="📁  " + leaf,
                            values=("", "", "", "", ""), open=True,
                            tags=("folder",))
            nodes[path] = nid
            return nid

        counts: dict[str, int] = {}
        shown = 0
        for o in uni.objects:
            kind = o.get("kind", "") or "?"
            counts[kind] = counts.get(kind, 0) + 1
            if want_kind != "all" and kind != want_kind:
                continue
            name = o.get("name") or ""
            sql = " ".join((o.get("select") or "").split())
            where = " ".join((o.get("where") or "").split())
            if where:
                sql = (sql + "   [WHERE] " + where) if sql else "[WHERE] " + where
            if term and term not in name.lower() and term not in sql.lower():
                continue
            node = tv.insert(
                folder_node(o.get("folder", "") or ""), "end",
                text=f'{self._KIND_ICON.get(kind, "•")}  {name}',
                values=(kind, o.get("dataType", ""), o.get("projection", ""),
                        self._object_flags(o), sql))
            # Açıklama varsa alt satırda; nesne listesini şişirmesin diye
            # yalnızca doluysa ekleniyor.
            if o.get("description"):
                tv.insert(node, "end", text="🛈  " + o["description"][:120],
                          values=("", "", "", "", ""))
            shown += 1

        # Tablolar → kolonlar ("KOLON:tip")
        n_col = 0
        for tbl, cols in (uni.tables or {}).items():
            hit = [c for c in cols
                   if not term or term in str(c).lower() or term in tbl.lower()]
            n_col += len(cols)
            if term and not hit:
                continue
            node = tt.insert("", "end", text=f"🗃️  {tbl}  ({len(cols)})",
                             values=("",), tags=("folder",))
            for c in hit:
                cname, _, dtype = str(c).partition(":")
                tt.insert(node, "end", text="   " + cname, values=(dtype,))

        parts = [f"{cnt} {kind}" for kind, cnt in sorted(counts.items())]
        parts.append(f"{len(uni.tables or {})} {t('unidet.tables')}")
        parts.append(f"{n_col} {t('unidet.columns')}")
        if term or want_kind != "all":
            parts.append(f"→ {shown} {t('unidet.matched')}")
        if getattr(uni, "content_source", "") == "cms":
            parts.append(t("unidet.from_cms"))
        self.unidet_count.set("   ·   ".join(parts))

    @staticmethod
    def _object_flags(o: dict) -> str:
        """Nesnenin IDT'de ayarlanmış özelliklerini kısa rozetlere çevirir.

        Yalnız VARSAYILANDAN SAPAN durumlar yazılır; aksi hâlde her satır
        aynı metinle dolar ve göz hiçbir şey seçemez.
        """
        f = []
        durum = (o.get("state") or "").upper()
        if durum and durum not in ("ACTIVE", "ACTIVE_STATE"):
            f.append("⏻ " + durum.title())
        erisim = (o.get("accessLevel") or "").upper()
        if erisim and erisim not in ("PUBLIC", "PUBLIC_LEVEL"):
            f.append("🔐 " + erisim.title())
        if o.get("inResults") is False:
            f.append("⊘" + t("unidet.f_result"))
        if o.get("inConditions") is False:
            f.append("⊘" + t("unidet.f_cond"))
        if o.get("inSort") is False:
            f.append("⊘" + t("unidet.f_sort"))
        if o.get("lov"):
            f.append("☰ " + str(o["lov"])[:14])
        if o.get("geo"):
            f.append("🌍")
        if o.get("highPrecision"):
            f.append("¹⁰")
        if o.get("mandatory"):
            f.append("❗" + t("unidet.f_mandatory"))
        if o.get("onUniverse"):
            f.append(t("unidet.f_on_universe"))
        if o.get("onLov"):
            f.append(t("unidet.f_on_lov"))
        return "  ".join(f)

    def _fill_universe_extras(self, inf, uni):
        """Bilgi sekmesine universe düzeyi ayarları ve nesneleri ekler."""
        st = uni.settings or {}
        if st:
            g = inf.insert("", "end", text=t("unidet.grp_settings"), open=True,
                           values=("",), tags=("grp",))
            if st.get("description"):
                inf.insert(g, "end", text=t("unicol.desc"),
                           values=(st["description"],))
            satir = t("unidet.set_rows_limited") + f'  ({st.get("sizeLimit", 0):,})'                 if st.get("sizeLimited") else t("unidet.set_unlimited")
            inf.insert(g, "end", text=t("unidet.set_rows"), values=(satir,))
            sure = f'{st.get("timeLimit", 0)} sn' if st.get("timeLimited")                 else t("unidet.set_unlimited")
            inf.insert(g, "end", text=t("unidet.set_time"), values=(sure,))
            evet, hayir = t("common.yes"), t("common.no")
            inf.insert(g, "end", text=t("unidet.set_subq"),
                       values=(evet if st.get("subqueries") else hayir,))
            inf.insert(g, "end", text=t("unidet.set_combq"),
                       values=(evet if st.get("combinedQueries") else hayir,))
            if st.get("views"):
                inf.insert(g, "end", text=t("unidet.set_views"),
                           values=(", ".join(st["views"]),))

        if uni.parameters:
            g = inf.insert("", "end", values=("",), tags=("grp",), open=True,
                           text=f'{t("unidet.grp_params")}  ({len(uni.parameters)})')
            for p in uni.parameters:
                bilgi = []
                if p.get("prompted"):
                    bilgi.append(p.get("promptText") or t("unidet.prompted"))
                if p.get("dataType"):
                    bilgi.append(str(p["dataType"]))
                if p.get("multiValue"):
                    bilgi.append(t("unidet.multi"))
                if p.get("listOnly"):
                    bilgi.append(t("unidet.list_only"))
                if p.get("hidden"):
                    bilgi.append(t("schema.hidden"))
                inf.insert(g, "end", text=p.get("name", ""),
                           values=("  ·  ".join(bilgi),))

        if uni.lovs:
            g = inf.insert("", "end", values=("",), tags=("grp",),
                           text=f'{t("unidet.grp_lovs")}  ({len(uni.lovs)})')
            for l in uni.lovs:
                ek = [l.get("kind", "")]
                if l.get("hidden"):
                    ek.append(t("schema.hidden"))
                inf.insert(g, "end", text=l.get("name", ""),
                           values=("  ·  ".join(x for x in ek if x),))

        if uni.navigation_paths:
            g = inf.insert("", "end", values=("",), tags=("grp",), open=True,
                           text=f'{t("unidet.grp_nav")}  ({len(uni.navigation_paths)})')
            for n in uni.navigation_paths:
                inf.insert(g, "end", text=n.get("name", ""),
                           values=(" → ".join(n.get("dimensions") or []),))

        if uni.aggregates:
            g = inf.insert("", "end", values=("",), tags=("grp",),
                           text=f'{t("unidet.grp_agg")}  ({len(uni.aggregates)})')
            for a in uni.aggregates:
                inf.insert(g, "end", text=a.get("table", ""),
                           values=(", ".join(a.get("objects") or []),))

    def _read_universe_content(self):
        """Seçili (ya da tüm) universe'lerin içeriğini CMS oturumuyla okur."""
        defs = list(getattr(self.result, "universe_defs", []) or [])
        if not defs:
            messagebox.showinfo(t("app.title"), t("uni.none"))
            return
        from ..parser import cms_download as cms
        ready, why = cms.universe_environment_status()
        if not ready:
            messagebox.showwarning(t("app.title"),
                                   t("uni.env_missing") + "\n\n" + why)
            return
        from . import connection as conn
        from .universe_dialog import UniverseContentDialog
        # Bağlantı bilgileri TEK kaynaktan: CMS Bağlantısı sayfası.
        # Parola yalnız oturum belleğindeyse gelir; diske hiç yazılmaz.
        defaults = conn.load()
        # Kapsam (tümü / yalnız seçili) pencerede seçilir; varsayılan tümü.
        UniverseContentDialog(self.master, defs, self._on_universe_content,
                              defaults, selected=self._selected_universe())

    def _on_universe_content(self, read_result):
        """UniverseReader sonucunu UniverseInfo nesnelerine işler."""
        by_name: dict[str, object] = {}
        for u in getattr(self.result, "universe_defs", []) or []:
            by_name.setdefault(os.path.splitext(u.name)[0].lower(), u)
        filled = 0
        for st in read_result.universes:
            u = by_name.get(os.path.splitext(st.name)[0].lower())
            if u is None:
                continue
            u.objects = st.objects or []
            u.tables = st.tables or {}
            u.content_error = st.error or ""
            u.content_source = st.source or ""
            # Alias tabloların kolonu kaynak tablodadır; Java tarafı
            # devralıyor, eski yardımcıyla okunmuşsa burada tamamlanır.
            u.table_infos = resolve_aliases(st.table_infos or [])
            u.joins = st.joins or []
            u.contexts = st.contexts or []
            u.settings = st.settings or {}
            u.parameters = st.parameters or []
            u.lovs = st.lovs or []
            u.navigation_paths = st.navigation_paths or []
            u.aggregates = st.aggregates or []
            u.views = st.views or []
            u.df_settings = st.df_settings or {}
            if u.has_content:
                filled += 1
        self._refresh_universe_defs()
        self._show_universe_detail(self._selected_universe())
        self._refresh_schema_page()
        self._refresh_df_page()
        # Universe içeriği değişti: lineage indeksi artık eski — yeniden kurulsun
        self.tab_impact.set_result(self.result)
        self._set_status(f"{filled} {t('uni.filled')}")

    def _sort_universes(self, key: str):
        if self._uni_sort_key == key:
            self._uni_sort_rev = not self._uni_sort_rev
        else:
            self._uni_sort_key, self._uni_sort_rev = key, False
        self._refresh_universe_defs()

    def _refresh_universe_defs(self):
        """Universe sayfasını doldurur (arşivde universe yoksa boş kalır)."""
        tv = getattr(self, "uni_table", None)
        if tv is None:
            return
        tv.delete(*tv.get_children())
        defs = list(getattr(self.result, "universe_defs", []) or [])
        conns = list(getattr(self.result, "connections", []) or [])
        if self._uni_sort_key:
            k = self._uni_sort_key

            def sk(u):
                if k == "size":
                    return u.size
                if k == "connections":
                    return ", ".join(u.connections).lower()
                return str(getattr(u, k, "")).lower()

            defs.sort(key=sk, reverse=self._uni_sort_rev)
        for i, u in enumerate(defs):
            tv.insert("", "end", tags=(("odd",) if i % 2 else ()), values=(
                u.name, u.folder or "—", ", ".join(u.connections) or "—",
                u.data_foundation or "—", u.owner or "—",
                (u.updated or "")[:10] or "—", f"{u.size:,}", u.cuid))
        # başlıklarda sıralama oku
        for key, tkey, _w in self.UNI_COLUMNS:
            arrow = ""
            if key == self._uni_sort_key:
                arrow = "  ▲" if not self._uni_sort_rev else "  ▼"
            tv.heading(key, text=t(tkey) + arrow)

        # --- sol gezinme listesi (arama kutusuna göre süzülür) -----------
        nav = getattr(self, "uni_nav", None)
        n_shown = len(defs)
        if nav is not None:
            keep = self._selected_universe()
            nav.delete(*nav.get_children())
            self._uni_nav_cuid = {}
            term = self._uni_search_term()
            sel_item = None
            n_shown = 0
            for u in defs:
                if term and term not in u.name.lower() and term not in (u.folder or "").lower():
                    continue
                n_obj = len(u.objects)
                item = nav.insert(
                    "", "end", text=u.name,
                    values=(n_obj if n_obj else "—",),
                    tags=(("hascontent",) if u.has_content else ()))
                self._uni_nav_cuid[item] = u.cuid
                n_shown += 1
                if keep is not None and u.cuid == keep.cuid and u.name == keep.name:
                    sel_item = item
            if sel_item:
                nav.selection_set(sel_item)
                nav.see(sel_item)

        n_content = sum(1 for u in defs if u.has_content)
        parts = [f"🗄️ {len(defs)} {t('uni.count')}"]
        if term := self._uni_search_term():
            parts.append(f"🔎 {n_shown} {t('uni.matched')}")
        parts.append(f"🔓 {n_content}/{len(defs)} {t('uni.content_read')}")
        if conns:
            parts.append(f"🔌 {len(conns)} {t('uni.conn_count')}: " + ", ".join(conns))
        self.uni_summary.set("   ·   ".join(parts) if defs else t("uni.none"))
        if self._selected_universe() is None:
            self._show_universe_detail(None)

    def _export_universes(self):
        """Universe listesini CSV olarak dışa aktarır."""
        defs = list(getattr(self.result, "universe_defs", []) or [])
        if not defs:
            messagebox.showinfo(t("app.title"), t("dlg.nothing_export"))
            return
        path = filedialog.asksaveasfilename(
            title=t("dlg.save_csv"), defaultextension=".csv",
            filetypes=[("CSV", "*.csv"), (t("dlg.all_files"), "*.*")],
            initialfile="universe_listesi.csv")
        if not path:
            return
        import csv
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow([t(c[1]) for c in self.UNI_COLUMNS] + [t("unicol.desc")])
                for u in defs:
                    w.writerow([u.name, u.folder, ", ".join(u.connections),
                                u.data_foundation, u.owner, u.updated,
                                u.size, u.cuid, u.description])
            self._set_status(f'{t("dlg.csv_saved")} {path}')
            messagebox.showinfo(t("app.title"), f'{t("dlg.csv_saved")}\n{path}')
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(t("app.title"), f'{t("dlg.csv_error")}\n{exc}')

    # ------------------------------------------------------------- ana sayfa
    # (sıra no, simge kod noktası, i18n öneki, komut anahtarı)
    # Kod noktaları Segoe Fluent Icons / MDL2 Assets ortak aralığından; hangi
    # glifin ne olduğu EZBERDEN değil, numune tablosu basılıp bakılarak
    # seçildi (16.12.2026). Font yoksa sıra numarası gösterilir.
    # (sıra, simge adı, i18n öneki, komut)
    # Simge adları ui/icons.py'deki ÇİZİLEN simgelerdir; yazı tipine bağlı
    # değiller. Eskiden Segoe Fluent Icons kod noktalarıydı ve kurulu sürümde
    # CJK yedeklemesine düşüp "Çince gibi" bir glif basıyordu.
    _HOME_TILES = [
        ("01", "ice_aktar",   "home.import",    "import"),
        ("02", "indir",       "home.cms",       "cms"),
        ("03", "tablo",       "home.analysis",  "analysis"),
        ("04", "katman",      "home.universes", "universes"),
        ("05", "akis",        "home.impact",    "impact"),
        ("06", "balon",       "home.notes",     "notes"),
        ("07", "klasor_yeni", "home.newproj",   "newproj"),
        ("08", "klasor_acik", "home.openproj",  "openproj"),
    ]

    def _build_home(self, parent):
        wrap = ttk.Frame(parent, padding=(28, 22))
        wrap.pack(fill="both", expand=True)

        ttk.Label(wrap, text=t("home.heading"),
                  font=th.f_head(22)).pack(anchor="w")
        self.home_sub = ttk.Label(
            wrap, style="Muted.TLabel",
            text=t("app.subtitle"))
        self.home_sub.pack(anchor="w", pady=(2, 18))

        grid = ttk.Frame(wrap)
        grid.pack(fill="both", expand=True)
        for c in range(3):
            grid.columnconfigure(c, weight=1, uniform="tile")

        cmds = {
            "import": self._home_import, "cms": self._show_cms_only,
            "analysis": self._show_analysis, "notes": self._show_notes,
            "universes": self._show_universes,
            "impact": self._show_impact,
            "newproj": self._project_new, "openproj": self._project_open,
        }
        self.home_tiles = []
        # KART YÜKSEKLİĞİ: her satıra weight=1 veriliyordu; Tk artan yeri
        # satırlara dağıtınca kartlar 220 px'e çıkıp altlarında ~140 px boşluk
        # kalıyordu (ekran görüntüsüyle ölçüldü). Artık satırlar ağırlıksız —
        # kart kendi doğal yüksekliğinde durur — ve esneme en alttaki boş
        # satıra verilir, böylece ızgara yukarı yaslanır.
        for i, (sira, glif, tkey, key) in enumerate(self._HOME_TILES):
            title, desc = t(tkey + ".title"), t(tkey + ".desc")
            tile = tk.Frame(grid, bg=self.C_SURFACE, highlightthickness=1,
                            highlightbackground=self.C_BORDER, cursor="hand2")
            tile.grid(row=i // 3, column=i % 3, sticky="nsew", padx=8, pady=8)
            # Simge iki kez çizilir: kart zemini ve üzerine-gelince zemini
            # için. Kenar yumuşatma rengi zemine karıştırıldığından tek resim
            # kullanılsaydı fareyle üzerine gelince simgenin kenarında eski
            # zeminin halesi kalırdı.
            rs = icons.resim(glif, 22, th.ACCENT_700, self.C_SURFACE,
                             master=tile)
            rs_sec = icons.resim(glif, 22, th.ACCENT_700, self.C_SEL,
                                 master=tile)
            if rs is not None:
                ic = tk.Label(tile, image=rs, bg=self.C_SURFACE)
                ic.image, ic.image_sec = rs, rs_sec
            else:
                ic = tk.Label(tile, text=sira, bg=self.C_SURFACE,
                              fg=th.ACCENT_700, font=th.f_label(9), anchor="w")
            ic.pack(anchor="w", padx=16, pady=(th.SP_4, th.SP_2))
            tl = tk.Label(tile, text=title, bg=self.C_SURFACE, fg=self.C_TEXT,
                          font=th.f_head(15), anchor="w", justify="left")
            tl.pack(anchor="w", padx=16)
            # SABİT YÜKSEKLİK YOK. "height=2" denendi ve üç satıra sarılan
            # açıklamayı (Etki Analizi) kırptı. Satırdaki en uzun kart zaten
            # satır yüksekliğini belirliyor, sticky="nsew" diğerlerini ona
            # eşitliyor; kırpılma riski olmadan aynı sonucu veriyor.
            ds = tk.Label(tile, text=desc, bg=self.C_SURFACE, fg=self.C_MUTED,
                          font=th.f_body(9), anchor="nw", justify="left",
                          wraplength=300)
            ds.pack(anchor="w", fill="x", padx=16, pady=(th.SP_1, th.SP_4))

            # Açıklama kartın genişliğini kullansın; pencere daraldığında da
            # sarma noktası onunla birlikte daralsın.
            def on_resize(e, lbl=ds):
                yeni = max(160, e.width - 2 * 16)
                if abs(lbl.cget("wraplength") - yeni) > 4:
                    lbl.configure(wraplength=yeni)

            tile.bind("<Configure>", on_resize)

            def on_click(_e=None, fn=cmds[key]):
                fn()

            def on_enter(_e=None, w=tile, ws=(ic, tl, ds), sim=ic):
                w.configure(bg=self.C_SEL, highlightbackground="#aab6f5")
                for x in ws:
                    x.configure(bg=self.C_SEL)
                if getattr(sim, "image_sec", None) is not None:
                    sim.configure(image=sim.image_sec)

            def on_leave(_e=None, w=tile, ws=(ic, tl, ds), sim=ic):
                w.configure(bg=self.C_SURFACE, highlightbackground=self.C_BORDER)
                for x in ws:
                    x.configure(bg=self.C_SURFACE)
                if getattr(sim, "image", None) is not None:
                    sim.configure(image=sim.image)

            for w in (tile, ic, tl, ds):
                w.bind("<Button-1>", on_click)
                w.bind("<Enter>", on_enter)
                w.bind("<Leave>", on_leave)
            self.home_tiles.append((tile, ic, tl, ds))

        # Artan yer kartlara değil, en alttaki boş satıra gitsin.
        son = (len(self._HOME_TILES) - 1) // 3 + 1
        grid.rowconfigure(son, weight=1)

    def _home_import(self):
        """Ana sayfadan dosya/klasör seçimi: seçim yapılırsa analiz ekranına geçer."""
        self._show_analysis()          # araç çubuğu + analiz sayfası görünür olsun
        self._pick_file()

    def _show_home(self):
        """Ana sayfayı gösterir (araç çubuğu/özet/filtre gizli)."""
        self._set_chrome(False)
        self.v_page.set("home")
        self._show_selected_page()

    def _show_notes(self):
        self.v_page.set("notes")
        self._show_selected_page()

    def _show_impact(self):
        """Ana sayfadan Etki Analizi sayfasına geçer."""
        self.v_page.set("impact")
        self._show_selected_page()
        self.tab_impact.refresh()

    def _show_universes(self):
        """Analiz sayfasının 'Universe'ler' alt sayfasına geçer."""
        self._set_chrome(True)
        self.v_page.set("universes")
        self._show_selected_page()

    def _make_table(self, parent) -> ttk.Treeview:
        keys = [c[0] for c in COLUMNS]
        tree = ttk.Treeview(parent, columns=keys, show="headings", selectmode="browse")
        for key, title, width in COLUMNS:
            tree.heading(key, text=t(title), command=lambda k=key: self._sort_by(k))
            tree.column(key, width=width, anchor="w", stretch=(key in ("description", "universe")))
        tree.tag_configure("measure", background=th.MEASURE_BG, foreground=th.MEASURE_FG)
        tree.tag_configure("odd", background=th.NEUTRAL_100)

        vs = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
        hs = ttk.Scrollbar(parent, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        tree.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")
        hs.grid(row=1, column=0, sticky="ew")
        parent.rowconfigure(0, weight=1)
        parent.columnconfigure(0, weight=1)
        return tree

    # ------------------------------------------------------- CMS'ten indirme
    def _build_cms_tab(self, parent):
        """CMS'ten indirme — üç adımlı sihirbaz: Bağlan → Klasör seç → İndir."""
        from ..parser import cms_download as cms
        from ..parser import settings as _st

        wrap = ttk.Frame(parent, padding=(th.SP_6, th.SP_4))
        wrap.pack(fill="both", expand=True)
        wrap.columnconfigure(0, weight=1)
        wrap.rowconfigure(3, weight=1)

        # ---------------------------------------------------- adım şeridi
        strip = tk.Frame(wrap, bg=th.BG)
        strip.grid(row=0, column=0, sticky="ew")
        self._cms_step_heads = []
        for n, label in enumerate((t("cms.step1"), t("cms.step2"), t("cms.step3")),
                                  start=1):
            cell = tk.Frame(strip, bg=th.BG, cursor="hand2")
            cell.grid(row=0, column=n - 1, sticky="nsew")
            strip.columnconfigure(n - 1, weight=1, uniform="step")
            num = tk.Label(cell, text=str(n), bg=th.BG, fg=th.NEUTRAL_700,
                           font=th.f_head(15), width=2, highlightthickness=1,
                           highlightbackground=th.DIVIDER)
            num.pack(side="left", padx=(0, th.SP_3), pady=th.SP_3)
            box = tk.Frame(cell, bg=th.BG)
            box.pack(side="left", fill="x", expand=True)
            tk.Label(box, text=f'{t("cms.step").upper()} {n}', bg=th.BG, fg=th.NEUTRAL_600,
                     font=th.f_label(8), anchor="w").pack(anchor="w")
            name = tk.Label(box, text=label.upper(), bg=th.BG, fg=th.TEXT,
                            font=th.f_head(14), anchor="w")
            name.pack(anchor="w")
            for w in (cell, num, box, name):
                w.bind("<Button-1>", lambda _e, k=n: self._cms_show_step(k))
            self._cms_step_heads.append((cell, num, name))
        th.hairline(wrap).grid(row=1, column=0, sticky="ew", pady=(th.SP_3, 0))

        # ------------------------------------------------- ortam durumu
        ok, msg = cms.lcm_environment_status()
        self.cms_env_ok = ok
        env = tk.Label(wrap, text=("✓ " if ok else "⚠ ") + msg.replace("\n", "   ·   "),
                       bg=th.ACCENT_100 if ok else th.NEUTRAL_100,
                       fg=th.ACCENT_800 if ok else th.NEUTRAL_800,
                       anchor="w", padx=th.SP_4, pady=th.SP_2, font=th.f_body(9),
                       justify="left", wraplength=1000,
                       highlightthickness=1,
                       highlightbackground=th.ACCENT_300 if ok else th.DIVIDER)
        env.grid(row=2, column=0, sticky="ew", pady=(th.SP_3, th.SP_4))
        self.cms_env_label = env

        # ------------------------------------------------------ değişkenler
        self.cms_host = tk.StringVar(value=_st.get("cms_host"))
        self.cms_user = tk.StringVar(value=_st.get("cms_user"))
        self.cms_pass = tk.StringVar()
        self.cms_auth = tk.StringVar(value=_st.get("cms_auth") or cms.AUTH_TYPES[0])
        self.cms_out = tk.StringVar(value=_st.get("export_dir"))
        self.cms_deps = tk.BooleanVar(value=False)
        self.cms_top = tk.StringVar(value="500")
        self.cms_folder_infos: list = []
        self._cms_checked: set[str] = set()
        self._cms_running = False

        holder = ttk.Frame(wrap)
        holder.grid(row=3, column=0, sticky="nsew")
        holder.rowconfigure(0, weight=1)
        holder.columnconfigure(0, weight=1)
        self._cms_steps = {}
        for n in (1, 2, 3):
            f = ttk.Frame(holder)
            f.grid(row=0, column=0, sticky="nsew")
            self._cms_steps[n] = f
        self._build_cms_step1(self._cms_steps[1])
        self._build_cms_step2(self._cms_steps[2])
        self._build_cms_step3(self._cms_steps[3])
        self._cms_show_step(1)

    # ------------------------------------------------------- adım 1: bağlan
    def _build_cms_step1(self, parent):
        from ..parser import cms_download as cms

        # KAYDIRMA — kullanıcı "bağlan ekranında kaydırma çubuğu yok" dedi.
        # Adım 1 dar bir pencerede (ya da Windows ölçeklemesi %125'te) taşıyor
        # ve alttaki alanlara ulaşılamıyordu. Bütün içerik kaydırılabilir bir
        # alana giriyor; çubuk yalnız gerektiğinde çıkar, sığdığında görünmez.
        parent.rowconfigure(0, weight=1)
        parent.columnconfigure(0, weight=1)
        _kaydir = ScrollFrame(parent, bg=th.BG)
        _kaydir.grid(row=0, column=0, sticky="nsew")
        self.cms_step1_scroll = _kaydir
        _dis = parent                   # düğme satırı burada kalacak (sabit)
        parent = _kaydir.inner          # form ve seçenekler buraya kurulur

        form = ttk.Frame(parent)
        form.pack(fill="x", pady=(0, th.SP_4))

        def field(r, label, var, show=None, width=40):
            ttk.Label(form, text=label.upper(), style="Kicker.TLabel").grid(
                row=r * 2, column=0, sticky="w", pady=(th.SP_3, 0))
            ttk.Entry(form, textvariable=var, width=width, show=show).grid(
                row=r * 2 + 1, column=0, sticky="w")

        field(0, t("cms.host"), self.cms_host)
        field(1, t("cms.user"), self.cms_user)
        field(2, t("cms.password"), self.cms_pass, show="•")

        ttk.Label(form, text=t("cms.auth").upper(), style="Kicker.TLabel").grid(
            row=6, column=0, sticky="w", pady=(th.SP_3, 0))
        row = ttk.Frame(form)
        row.grid(row=7, column=0, sticky="w")
        ttk.Combobox(row, textvariable=self.cms_auth, values=cms.AUTH_TYPES,
                     state="readonly", width=18).pack(side="left")

        ttk.Label(form, text=t("cms.target").upper(), style="Kicker.TLabel").grid(
            row=8, column=0, sticky="w", pady=(th.SP_3, 0))
        out = ttk.Frame(form)
        out.grid(row=9, column=0, sticky="w")
        ttk.Entry(out, textvariable=self.cms_out, width=32).pack(side="left")
        ttk.Button(out, text=t("common.browse"), command=self._cms_pick_out).pack(
            side="left", padx=(th.SP_2, 0))

        opt = ttk.Frame(parent)
        opt.pack(fill="x", pady=(0, th.SP_4))
        lim = ttk.Frame(opt)
        lim.pack(anchor="w", pady=(0, th.SP_1))
        ttk.Label(lim, text=t("cms.top_limit")).pack(side="left")
        ttk.Combobox(lim, textvariable=self.cms_top,
                     values=["200", "500", "1000", "5000", t("cms.unlimited")],
                     state="readonly", width=10).pack(side="left", padx=(th.SP_2, 0))
        ttk.Checkbutton(opt, text=t("cms.deps"), variable=self.cms_deps).pack(anchor="w")
        ttk.Label(opt, style="Muted.TLabel", text=t("cms.deps_hint")).pack(anchor="w")

        # Düğmeler ve durum şeridi kaydırma alanının DIŞINDA, ağırlıksız bir
        # satırda: Tk ağırlıksız satırları küçültmediği için pencere ne kadar
        # kısa olursa olsun görünür kalırlar. Form yukarıda kayar.
        _alt = ttk.Frame(_dis)
        _alt.grid(row=1, column=0, sticky="ew", pady=(th.SP_2, 0))
        _dis.rowconfigure(1, weight=0)

        act = ttk.Frame(_alt)
        act.pack(fill="x", pady=(0, th.SP_3))
        self.cms_test_btn = ttk.Button(act, text=t("cms.test"), command=self._cms_test)
        self.cms_test_btn.pack(side="left")
        ttk.Button(act, text=t("cms.save_conn"),
                   command=self._cms_save_conn).pack(side="left", padx=(th.SP_2, 0))
        ttk.Button(act, text=t("cms.next_folders"), style="Accent.TButton",
                   command=lambda: self._cms_show_step(2)).pack(side="left",
                                                                padx=(th.SP_2, 0))

        # Ne kaydedildiğini gösteren şerit (parola asla kaydedilmez)
        note = tk.Frame(_alt, bg=th.BG, highlightthickness=1,
                        highlightbackground=th.DIVIDER)
        note.pack(fill="x")
        self.cms_conn_state = tk.Label(
            note, bg=th.BG, fg=th.NEUTRAL_700, font=th.f_body(9), anchor="w",
            padx=th.SP_4, pady=th.SP_2, justify="left",
            text=t("cms.save_conn_hint"))
        self.cms_conn_state.pack(fill="x")

    def _cms_save_conn(self):
        """Bağlantı bilgilerini settings.json'a yazar — parola HARİÇ."""
        from ..parser import settings as _st
        data = _st.load().copy()
        data["cms_host"] = self.cms_host.get().strip()
        data["cms_user"] = self.cms_user.get().strip()
        data["cms_auth"] = self.cms_auth.get()
        outdir = self.cms_out.get().strip()
        if outdir:
            data["export_dir"] = outdir
        ok, info = _st.save(data)
        if ok:
            self.cms_conn_state.configure(
                fg=th.ACCENT_700,
                text=f"{t('cms.save_conn_ok')} — {data['cms_host']} · "
                     f"{data['cms_user']} · {data['cms_auth']}   "
                     f"{t('cms.save_conn_nopass')}")
            self._set_status(f'{t("cms.saved_status")} {info}')
        else:
            self.cms_conn_state.configure(fg=th.DANGER,
                                          text=t("cms.save_conn_fail") + " " + info)
            self._show_error_strip(t("cms.save_conn_fail") + " " + info)

    # -------------------------------------------------- adım 2: klasör seç
    def _build_cms_step2(self, parent):
        parent.rowconfigure(1, weight=1)
        parent.columnconfigure(0, weight=1)

        head = ttk.Frame(parent)
        head.grid(row=0, column=0, sticky="ew", pady=(0, th.SP_2))
        ttk.Label(head, style="Muted.TLabel", text=t("cms.folders_hint")).pack(side="left")
        ttk.Button(head, text=t("cms.fetch_folders"),
                   command=self._cms_fetch_folders).pack(side="right")

        body = ttk.Frame(parent)
        body.grid(row=1, column=0, sticky="nsew")
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        self.cms_folders = ttk.Treeview(body, columns=("n",), show="tree headings",
                                        selectmode="browse")
        self.cms_folders.heading("#0", text=t("cms.col_folder"))
        self.cms_folders.heading("n", text=t("cms.col_reports"))
        self.cms_folders.column("#0", width=420, stretch=True)
        self.cms_folders.column("n", width=80, anchor="e", stretch=False)
        fvs = ttk.Scrollbar(body, orient="vertical", command=self.cms_folders.yview)
        self.cms_folders.configure(yscrollcommand=fvs.set)
        self.cms_folders.grid(row=0, column=0, sticky="nsew")
        fvs.grid(row=0, column=1, sticky="ns")
        self.cms_folders.bind("<Button-1>", self._cms_toggle_check)
        self.cms_folders.bind("<space>", self._cms_toggle_focused)
        self.cms_folders.bind("<Return>", self._cms_toggle_focused)

        bar = ttk.Frame(parent)
        bar.grid(row=2, column=0, sticky="ew", pady=(th.SP_3, 0))
        ttk.Button(bar, text=t("cms.select_all"),
                   command=lambda: self._cms_check_all(True)).pack(side="left")
        ttk.Button(bar, text=t("cms.clear_sel"),
                   command=lambda: self._cms_check_all(False)).pack(
            side="left", padx=(th.SP_2, 0))
        ttk.Button(bar, text=t("cms.next_download"), style="Accent.TButton",
                   command=lambda: self._cms_show_step(3)).pack(side="right")
        ttk.Button(bar, text=t("common.back"),
                   command=lambda: self._cms_show_step(1)).pack(
            side="right", padx=(0, th.SP_2))

    # ------------------------------------------------------- adım 3: indir
    def _build_cms_step3(self, parent):
        # DÜZEN — 16.12.2026'da baştan kuruldu.
        #
        # Eski hâli grid ağırlıklarına dayanıyordu (ayar kutusu weight=1, iş
        # kaydı weight=4) ve kullanıcı "log sekmeleri en altta çük kadar bir
        # kısımda gösteriliyor, böyle tasarım olmaz" dedi. Haklıydı; sebebi de
        # Tk'nin iyi bilinen bir davranışı:
        #
        #   AĞIRLIK ARTAN YERİ PAYLAŞTIRIR, TOPLAM YERİ DEĞİL.
        #
        # Ayar kutusunun doğal yüksekliği ~500 px olduğu için önce o 500 px'i
        # alıyor, iş kaydına ancak ARTAN yerin 4/5'i kalıyordu. 4:1 oran
        # kâğıtta doğru, ekranda yanlış görünüyordu.
        #
        # Yeni düzen bu tuzağı tamamen bırakıyor:
        #   • Ayarlar ile iş kaydı arasında SÜRÜKLENEBİLİR BİR AYRAÇ var
        #     (ttk.PanedWindow). Oran kullanıcının elinde; ayrıca iş kaydı
        #     varsayılan olarak daha büyük payla açılıyor.
        #   • Ayarlar bölmesi kendi içinde kaydırılıyor — kullanıcının istediği
        #     "sayfa aşağı doğru uzasın, kaydırarak hepsi görülsün" davranışı.
        #   • İlerleme ve düğme çubuğu ayracın DIŞINDA, ağırlıksız satırlarda:
        #     pencere ne kadar kısalırsa kısalsın asla kaybolmazlar. (Sayfanın
        #     tamamını kaydırılabilir yapmak bu düğmeleri de kaydırırdı; uzun
        #     süren bir işte "Durdur"un ekrandan çıkması kabul edilemez.)
        parent.rowconfigure(0, weight=1, minsize=180)   # ayraçlı gövde
        parent.rowconfigure(1, weight=0)                # ilerleme — hep görünür
        parent.rowconfigure(2, weight=0)                # düğmeler — hep görünür
        parent.columnconfigure(0, weight=1)

        bolme = ttk.PanedWindow(parent, orient="vertical")
        bolme.grid(row=0, column=0, sticky="nsew")
        self.cms_bolme = bolme

        ust = ttk.Frame(bolme)
        ust.rowconfigure(0, weight=1)
        ust.columnconfigure(0, weight=1)
        alt_log = ttk.Frame(bolme)
        # weight: ayraç sürüklenmeden önceki varsayılan pay. İş kaydı 3 kat
        # büyük açılıyor; kullanıcının ilk şikâyeti tam buydu.
        bolme.add(ust, weight=1)
        bolme.add(alt_log, weight=3)

        # --- Yöntem seçimi -------------------------------------------------
        # İki yol da CMS'ten aynı raporları getirir ama maliyetleri çok farklı;
        # kullanıcı bunu bilmeden seçemez, o yüzden fark burada yazılı.
        #
        # TASARIM KARARI (16.12.2026): önce ÜÇ yöntemin de açıklaması ve
        # ayarları AYNI ANDA ekrandaydı — ~15 satır gri metin, gerçek
        # kontrollerle yarışıyordu ve kutu tek başına 725 px istiyordu.
        # Ekran görüntüsüne bakılarak değiştirildi: artık yalnız SEÇİLİ
        # yöntemin gövdesi açık, diğerleri katlı. Her yöntem kendi kutusunda
        # durduğu için gizleyip göstermek sırayı bozmuyor.
        self.cms_scroll = ScrollFrame(ust, bg=th.BG)
        self.cms_scroll.grid(row=0, column=0, sticky="nsew",
                             pady=(0, th.SP_2))
        yol = ttk.LabelFrame(self.cms_scroll.inner, text=t("cms.method"))
        yol.pack(fill="x", expand=True)
        self.cms_method = tk.StringVar(value="direct")
        self._cms_yontem_govde = {}

        def yontem(deger, baslik, ipucu):
            kutu = ttk.Frame(yol)
            kutu.pack(fill="x", padx=th.SP_3, pady=(th.SP_2, 0))
            ttk.Radiobutton(kutu, text=baslik, value=deger,
                            variable=self.cms_method,
                            command=self._cms_method_changed).pack(anchor="w")
            govde = ttk.Frame(kutu)
            govde.pack(fill="x", padx=(th.SP_4, 0))
            self._ayrinti_kutusu(govde, *self._cumle_ayir(ipucu))
            self._cms_yontem_govde[deger] = govde
            return govde

        yontem("direct", t("cms.method_direct"), t("cms.method_direct_hint"))
        yontem("lcm", t("cms.method_lcm"), t("cms.method_lcm_hint"))
        goc_govde = yontem("goc", t("cms.method_goc"), t("cms.method_goc_hint"))
        # DÖRDÜNCÜ YÖNTEM — kullanıcı 16.12.2026: "paketi indirmeden,
        # kaynaktan direkt hedef sisteme yükleme özelliği istemiştim."
        # Özellik v1.12.0'da vardı ama "Göç paketleri"nin ALTINDA bir onay
        # kutusuydu; sayfanın adı "CMS'ten İndir", düğmenin adı "İndir".
        # Her tabela "indirme" derken kimse orada "indirme" seçeneği aramaz.
        # Artık kendi başına bir yöntem: görünür, adı ne yaptığını söylüyor.
        gocd_govde = yontem("gocd", t("cms.method_gocd"),
                            t("cms.method_gocd_hint"))
        ttk.Frame(yol, height=th.SP_2).pack(fill="x")

        # --- Göç ayarları ---------------------------------------------------
        # "Göç paketleri" ve "Doğrudan göç" aynı planlayıcıyı kullanır, bu
        # yüzden aynı ayarlara ihtiyaç duyarlar. İki ayrı widget kümesi
        # kuruluyor ama ikisi de AYNI tk değişkenlerine bağlı — kullanıcı
        # yöntemi değiştirince girdiği değerler kaybolmuyor.
        self.cms_goc_skeleton = tk.BooleanVar(value=True)
        self.cms_goc_schedules = tk.BooleanVar(value=True)
        self.cms_goc_system = tk.BooleanVar(value=False)
        self.cms_goc_chunk = tk.IntVar(value=200)
        self.cms_goc_opts = self._goc_ayar_bloku(goc_govde)
        self.cms_gocd_opts = self._goc_ayar_bloku(gocd_govde)

        # --- DOĞRUDAN HEDEFE (yerele dosya inmeden) ------------------------
        # Kullanıcı 16.12.2026: "indirme yapmadan da doğrudan hedef CMS'e
        # yükleme yapılabilmeli… bu sayede uygulamanın çalıştığı ortamda disk
        # şişmez, direkt hedefe atarız raporları." Ve sonra: "kaynaktan parça
        # parça otomatik olarak hedefe taşıma yapabileceğim."
        #
        # lcm_cli'de bunun karşılığı: action=promote + Source_* + Destination_*
        # ve exportLocation/importLocation'ın HİÇ VERİLMEMESİ.
        #
        # `cms_goc_target` artık kullanıcının tıkladığı bir kutu değil,
        # seçili yöntemden TÜRETİLEN bir bayrak: tek doğruluk kaynağı radyo
        # düğmesi. Aşağı akıştaki dallanmalar ve testler değişmeden çalışsın
        # diye değişken duruyor.
        from ..parser import cms_download as cms
        self.cms_goc_target = tk.BooleanVar(value=False)
        self.cms_goc_tbox = ttk.Frame(self.cms_gocd_opts)
        self.cms_goc_tbox.pack(fill="x", pady=(th.SP_2, 0))
        th.hairline(self.cms_goc_tbox).pack(fill="x", pady=(0, th.SP_2))
        self.cms_goc_thost = tk.StringVar()
        self.cms_goc_tuser = tk.StringVar(value="Administrator")
        self.cms_goc_tpass = tk.StringVar()
        self.cms_goc_tauth = tk.StringVar(value=cms.AUTH_TYPES[0])
        self.cms_goc_overwrite = tk.BooleanVar(value=True)
        hedef_satir = ttk.Frame(self.cms_goc_tbox)
        hedef_satir.pack(fill="x")
        for etiket, degisken, en, gizli in (
                (t("cms.goc_thost"), self.cms_goc_thost, 26, False),
                (t("cms.goc_tuser"), self.cms_goc_tuser, 16, False),
                (t("cms.goc_tpass"), self.cms_goc_tpass, 16, True)):
            ttk.Label(hedef_satir, text=etiket).pack(side="left",
                                                     padx=(0, th.SP_2))
            ttk.Entry(hedef_satir, textvariable=degisken, width=en,
                      show="•" if gizli else "").pack(side="left",
                                                      padx=(0, th.SP_4))
        ttk.Label(hedef_satir, text=t("cms.goc_tauth")).pack(side="left",
                                                             padx=(0, th.SP_2))
        ttk.Combobox(hedef_satir, textvariable=self.cms_goc_tauth, width=16,
                     state="readonly",
                     values=list(cms.AUTH_TYPES)).pack(side="left")
        ttk.Checkbutton(self.cms_goc_tbox, text=t("cms.goc_overwrite"),
                        variable=self.cms_goc_overwrite).pack(
            anchor="w", pady=(th.SP_1, 0))
        self._ayrinti_kutusu(self.cms_goc_tbox,
                             *self._cumle_ayir(t("cms.goc_target_hint")),
                             genislik=780)

        # --- Doğrudan indirme hız ayarları (yalnız "direct") ---------------
        self.cms_speed = ttk.Frame(self._cms_yontem_govde["direct"])
        self.cms_speed.pack(anchor="w", fill="x", pady=(th.SP_2, 0))
        self.cms_threads = tk.IntVar(value=1)
        self.cms_batch = tk.IntVar(value=25)
        self.cms_pause = tk.IntVar(value=2000)
        self.cms_incremental = tk.BooleanVar(value=True)
        hiz_satir = ttk.Frame(self.cms_speed)
        hiz_satir.pack(anchor="w", fill="x")
        for etiket, degisken, en, kucuk, buyuk in (
                (t("cms.threads"), self.cms_threads, 4, 1, 8),
                (t("cms.batch"), self.cms_batch, 5, 1, 500),
                (t("cms.pause"), self.cms_pause, 6, 0, 60000)):
            ttk.Label(hiz_satir, text=etiket).pack(side="left", padx=(0, th.SP_2))
            ttk.Spinbox(hiz_satir, from_=kucuk, to=buyuk, width=en,
                        textvariable=degisken).pack(side="left", padx=(0, th.SP_4))
        ttk.Checkbutton(hiz_satir, text=t("cms.incremental"),
                        variable=self.cms_incremental).pack(side="left")
        self._ayrinti_kutusu(self.cms_speed,
                             *self._cumle_ayir(t("cms.threads_hint")),
                             genislik=800)

        # --- İŞ KAYDI (ayracın alt bölmesi) --------------------------------
        # Artık sayfanın en altındaki ince bir şerit değil, kendi başlığı ve
        # araç çubuğu olan bir bölme. Uzun süren bir işte kullanıcının tek
        # geri bildirimi bu; Nielsen'in "sistem durumunun görünürlüğü"
        # kuralının bu ekrandaki karşılığı.
        alt_log.rowconfigure(1, weight=1)
        alt_log.columnconfigure(0, weight=1)
        log_bas = ttk.Frame(alt_log)
        log_bas.grid(row=0, column=0, columnspan=2, sticky="ew",
                     pady=(th.SP_2, th.SP_1))
        ttk.Label(log_bas, text=t("cms.joblog").upper(),
                  style="Kicker.TLabel").pack(side="left")
        self.cms_log_wrap = tk.BooleanVar(value=False)
        ttk.Checkbutton(log_bas, text=t("cms.log_wrap"),
                        variable=self.cms_log_wrap,
                        command=self._cms_log_wrap_changed).pack(side="right")
        ttk.Button(log_bas, text=t("cms.log_save"),
                   command=self._cms_log_save).pack(side="right",
                                                    padx=(0, th.SP_3))
        ttk.Button(log_bas, text=t("cms.clear_log"),
                   command=self._cms_clear_log).pack(side="right",
                                                     padx=(0, th.SP_2))

        self.cms_log = tk.Text(alt_log, height=8, wrap="none",
                               font=("Consolas", 9),
                               bg=th.BG, fg=th.NEUTRAL_800, relief="flat",
                               highlightthickness=1,
                               highlightbackground=th.DIVIDER,
                               padx=th.SP_3, pady=th.SP_2)
        lvs = ttk.Scrollbar(alt_log, orient="vertical",
                            command=self.cms_log.yview)
        self.cms_log_hsb = ttk.Scrollbar(alt_log, orient="horizontal",
                                         command=self.cms_log.xview)
        self.cms_log.configure(yscrollcommand=lvs.set,
                               xscrollcommand=self.cms_log_hsb.set)
        self.cms_log.grid(row=1, column=0, sticky="nsew")
        lvs.grid(row=1, column=1, sticky="ns")
        self.cms_log_hsb.grid(row=2, column=0, sticky="ew")
        self.cms_log.configure(state="disabled")

        # --- İlerleme: ayracın dışında, her zaman görünür -------------------
        self.cms_prog = ttk.Progressbar(parent, mode="determinate")
        self.cms_prog.grid(row=1, column=0, sticky="ew",
                           pady=(th.SP_3, th.SP_2))

        # --- Komut çubuğu: ayracın dışında, her zaman görünür ---------------
        act = ttk.Frame(parent)
        act.grid(row=2, column=0, sticky="ew")
        self.cms_btn = ttk.Button(act, text=t("cms.download"),
                                  style="Accent.TButton",
                                  command=self._cms_start)
        self.cms_btn.pack(side="left")
        # DURDUR — kullanıcı "durdur butonu falan yok, şu an başlattığım
        # indirmeyi nasıl durduracağımı düşünüyorum" dedi. İptal mantığı
        # zaten vardı ama tetikleyecek bir kontrol yoktu; tek çıkış yolu
        # uygulamayı kapatmaktı ve o da sunucuda çalışan lcm_cli'yi arkada
        # bırakıyordu.
        self.cms_stop_btn = ttk.Button(act, text=t("cms.stop"),
                                       command=self._cms_stop, state="disabled")
        self.cms_stop_btn.pack(side="left", padx=(th.SP_2, 0))
        # ANALİZ — kullanıcı "o klasör ve obje analizi indirme esnasında değil
        # ayrı bir buton olarak bağımsız yapılabilmeli" dedi. Bu düğme CMS'i
        # tarar, planı çıkarır ve gösterir; hiçbir şey indirmez. Plan
        # penceresinden "Başlat"a basılırsa göç oradan devam eder.
        self.cms_plan_btn = ttk.Button(act, text=t("cms.plan_only"),
                                       command=self._cms_plan_only)
        self.cms_plan_btn.pack(side="left", padx=(th.SP_4, 0))
        self.cms_analyze_btn = ttk.Button(act, text=t("cms.analyze_downloaded"),
                                          command=self._cms_analyze,
                                          state="disabled")
        self.cms_analyze_btn.pack(side="left", padx=(th.SP_2, 0))
        ttk.Button(act, text=t("common.back"),
                   command=lambda: self._cms_show_step(2)).pack(side="right")

        # Açılışta da katlı olmalı. Radyo düğmesi tıklanana kadar çağrılmazsa
        # üç gövde birden açık başlıyor — düzeltmenin yarısı hiç çalışmıyordu.
        self._cms_method_changed()
        self._cms_target_changed()
        # Ayraç ilk açılışta içeriğe göre yerleşsin; kullanıcı elle
        # sürüklediyse bir daha dokunma.
        self._cms_sash_elle = False
        bolme.bind("<ButtonRelease-1>", self._cms_sash_tutuldu)
        self._sash_planla("cms", self._cms_sash_yerlestir)
        parent.bind("<Destroy>", self._sash_isleri_iptal, add="+")

    def _sash_planla(self, alan: str, fn):
        """`after_idle` isteğini kaydeder ve eskisini iptal eder.

        NEDEN: pencere yıkıldıktan sonra bekleyen bir `after` işi ateşlenince
        Tcl `invalid command name "...._cms_sash_yerlestir"` hatası veriyor.
        Testler arka arkaya Tk kökü kurup yıktığı için bu her koşuda stderr'e
        düşüyor ve yayım betiği koşuyu başarısız sayıyordu.
        """
        kayit = getattr(self, "_sash_isleri", None)
        if kayit is None:
            kayit = self._sash_isleri = {}
        eski_id = kayit.get(alan)
        if eski_id:
            try:
                self.after_cancel(eski_id)
            except Exception:                         # noqa: BLE001
                pass
        try:
            kayit[alan] = self.after_idle(fn)
        except tk.TclError:
            kayit[alan] = None

    def _sash_isleri_iptal(self, _evt=None):
        """Pencere yıkılırken bekleyen ayraç işlerini iptal eder."""
        for anahtar, is_id in list(getattr(self, "_sash_isleri", {}).items()):
            if is_id:
                try:
                    self.after_cancel(is_id)
                except Exception:                     # noqa: BLE001
                    pass
            self._sash_isleri[anahtar] = None

    def _cms_sash_tutuldu(self, _evt=None):
        """Kullanıcı ayracı sürükledi — bundan sonra otomatik yerleştirme yok."""
        self._cms_sash_elle = True

    def _cms_sash_yerlestir(self):
        """Ayracı seçili yöntemin ayarlarına göre yerleştirir.

        Sabit bir oran işe yaramıyor: "Promotion Manager" seçiliyken ayarlar
        ~120 px, "Göç paketleyici" seçiliyken ~430 px istiyor. Sabit %30
        birincisinde boşluk, ikincisinde kaydırma demek. Bu yüzden ayarların
        DOĞAL yüksekliği esas alınır, üst sınır pencerenin yarısıdır — iş
        kaydı hiçbir zaman yarıdan azına düşmesin.

        Tek istisna "doğrudan hedef CMS": o kutu açılınca sunucu/kullanıcı/
        parola satırı %50'de tam ortasından kesiliyor ve kullanıcı doldurması
        gereken alanı görmek için kaydırmak zorunda kalıyordu. Yalnız o
        durumda sınır %65. Kalıcı olarak %65 yapmak yanlış olurdu: ölçüldü,
        iş kaydı 233 px'den 143 px'e düşüyor.
        """
        if getattr(self, "_cms_sash_elle", False):
            return
        bolme = getattr(self, "cms_bolme", None)
        if bolme is None or not bolme.winfo_exists():
            return
        bolme.update_idletasks()
        toplam = bolme.winfo_height()
        if toplam < 160:
            return                       # henüz çizilmedi; sonra yine denenir
        istenen = self.cms_scroll.dogal_yukseklik() + th.SP_4
        hedefli = (self.cms_method.get() == "gocd")
        oran = 0.65 if hedefli else 0.5
        hedef = max(120, min(istenen, int(toplam * oran)))
        try:
            bolme.sashpos(0, hedef)
        except tk.TclError:
            pass

    @staticmethod
    def _cumle_ayir(metin: str, en_az: int = 60) -> tuple:
        """Metni (ilk cümle, geri kalan) diye ayırır.

        `en_az`: ilk cümle bundan kısaysa bir sonraki cümleyi de alır — "Hedefe
        import edilir." gibi tek başına hiçbir şey anlatmayan bir satır
        kalmasın diye.
        """
        import re as _re
        yer = 0
        for m in _re.finditer(r"[.:!?]\s+", metin):
            yer = m.end()
            if yer >= en_az:
                break
        if not yer or yer >= len(metin) - 10:
            return metin, ""
        return metin[:yer].strip(), metin[yer:].strip()

    def _ayrinti_kutusu(self, parent, kisa: str, uzun: str, genislik: int = 820):
        """Tek satır açıklama + istenirse açılan ayrıntı.

        NEDEN: bu sayfadaki açıklamalar ölçülerek kazanılmış bilgi taşıyor ve
        silinmemeli; ama hepsi aynı anda ekranda dururken sayfa gri bir metin
        duvarına dönüyor ve asıl kontroller kayboluyor (kullanıcı: "hiç sayfa
        okunaklı değil"). Progressive disclosure: ilk cümle görünür, gerisi
        isteyene bir tıkla açılır.
        """
        kutu = ttk.Frame(parent)
        kutu.pack(anchor="w", fill="x", pady=(th.SP_1, 0))
        ttk.Label(kutu, text=kisa, style="Muted.TLabel", wraplength=genislik,
                  justify="left").pack(anchor="w")
        if not uzun:
            return kutu
        govde = ttk.Label(kutu, text=uzun, style="Muted.TLabel",
                          wraplength=genislik, justify="left")
        dugme = tk.Label(kutu, text="▸ " + t("common.details"), bg=th.BG,
                         fg=th.ACCENT, cursor="hand2", font=th.f_body(9))
        dugme.pack(anchor="w", pady=(1, 0))

        def cevir(_e=None):
            if govde.winfo_manager():
                govde.pack_forget()
                dugme.config(text="▸ " + t("common.details"))
            else:
                govde.pack(anchor="w", pady=(2, 0), before=dugme)
                dugme.config(text="▾ " + t("common.details"))
            if hasattr(self, "cms_bolme"):
                self._sash_planla("cms", self._cms_sash_yerlestir)

        dugme.bind("<Button-1>", cevir)
        return kutu

    # ---------------------------------------------------------- iş kaydı
    def _cms_log_wrap_changed(self):
        """Uzun lcm_cli satırları için satır kaydırma.

        Kapalıyken yatay çubuk gerekir, açıkken gereksizdir ve yer yer.
        """
        sar = self.cms_log_wrap.get()
        self.cms_log.configure(wrap="word" if sar else "none")
        (self.cms_log_hsb.grid_remove if sar else self.cms_log_hsb.grid)()

    def _cms_log_save(self):
        metin = self.cms_log.get("1.0", "end-1c")
        if not metin.strip():
            messagebox.showinfo(t("app.title"), t("cms.log_empty"))
            return
        yol = filedialog.asksaveasfilename(
            defaultextension=".log", initialfile="cms-is-kaydi.log",
            filetypes=[("Log", "*.log"), ("Metin", "*.txt")])
        if not yol:
            return
        try:
            with open(yol, "w", encoding="utf-8") as f:
                f.write(metin)
            messagebox.showinfo(t("app.title"), yol)
        except OSError as e:
            messagebox.showerror(t("app.title"), str(e))

    def _goc_ayar_bloku(self, parent):
        """Göç ayarlarını (iskelet / zamanlama / sistem / parça) kurar.

        İki yöntem de (paketli ve doğrudan) aynı planlayıcıyı kullandığı için
        aynı ayarlara ihtiyaç duyar. Widget'lar iki kez kuruluyor ama hepsi
        AYNI tk değişkenine bağlı; yöntem değişince girilen değer kaybolmaz.
        """
        kutu = ttk.Frame(parent)
        kutu.pack(anchor="w", fill="x", pady=(th.SP_2, 0))
        ttk.Checkbutton(kutu, text=t("cms.goc_skeleton"),
                        variable=self.cms_goc_skeleton).pack(anchor="w")
        ttk.Checkbutton(kutu, text=t("cms.goc_schedules"),
                        variable=self.cms_goc_schedules).pack(anchor="w")
        ttk.Checkbutton(kutu, text=t("cms.goc_system"),
                        variable=self.cms_goc_system).pack(anchor="w")
        satir = ttk.Frame(kutu)
        satir.pack(anchor="w", pady=(th.SP_1, 0))
        ttk.Label(satir, text=t("cms.goc_chunk")).pack(side="left",
                                                       padx=(0, th.SP_2))
        ttk.Spinbox(satir, from_=0, to=2000, increment=50, width=6,
                    textvariable=self.cms_goc_chunk).pack(side="left")
        self._ayrinti_kutusu(kutu, *self._cumle_ayir(t("cms.goc_hint")),
                             genislik=800)
        return kutu

    def _cms_target_changed(self):
        """Hedef CMS alanları yalnız "Doğrudan göç" seçiliyken etkin olsun.

        Alanlar artık yalnız o yöntemin gövdesinde duruyor; bu çağrı
        klavyeyle gezinmeyi de kapatmak için kalıyor.
        """
        if hasattr(self, "cms_goc_tbox"):
            self._cms_set_enabled(self.cms_goc_tbox,
                                  self.cms_method.get() == "gocd")

    def _cms_show_step(self, n: int):
        """Sihirbaz adımını gösterir ve şeritteki numarayı vurgular."""
        self._cms_step = n
        self._cms_steps[n].tkraise()
        for i, (cell, num, name) in enumerate(self._cms_step_heads, start=1):
            active = (i == n)
            cell.configure(bg=th.ACCENT_100 if active else th.BG)
            num.configure(bg=th.ACCENT if active else th.BG,
                          fg="#ffffff" if active else th.NEUTRAL_700,
                          highlightbackground=th.ACCENT if active else th.DIVIDER)
            name.configure(bg=th.ACCENT_100 if active else th.BG,
                           fg=th.ACCENT_900 if active else th.TEXT)
            for child in name.master.winfo_children():
                child.configure(bg=th.ACCENT_100 if active else th.BG)
            name.master.configure(bg=th.ACCENT_100 if active else th.BG)

    # --- klasör ağacı onay kutuları ---
    CHK_OFF, CHK_ON = "☐", "☑"

    def _cms_toggle_check(self, event):
        """Satır metnine tıklayınca ☐ ↔ ☑ değiştirir.

        ÖNEMLİ: Genişletme oku (indicator), başlık ve sütun ayıracı tıklamaları
        Treeview'ın KENDİ davranışına bırakılır ('break' döndürülmez); aksi
        halde klasörler açılıp kapanmaz.
        """
        tv = self.cms_folders
        region = tv.identify_region(event.x, event.y)
        if region in ("heading", "separator"):
            return None                      # sütun başlığı/ayıracı → varsayılan
        elem = str(tv.identify_element(event.x, event.y))
        if "indicator" in elem:
            return None                      # +/- oku → aç/kapa (varsayılan)
        item = tv.identify_row(event.y)
        if not item:
            return None
        self._cms_set_check(item, item not in self._cms_checked)
        return "break"

    def _cms_toggle_focused(self, _event=None):
        """Space/Enter ile odaktaki klasörü işaretler."""
        item = self.cms_folders.focus()
        if item:
            self._cms_set_check(item, item not in self._cms_checked)
        return "break"

    def _cms_set_check(self, item: str, on: bool):
        tv = self.cms_folders
        txt = tv.item(item, "text")
        body = txt[2:] if txt[:1] in (self.CHK_OFF, self.CHK_ON) else txt
        tv.item(item, text=f"{self.CHK_ON if on else self.CHK_OFF} {body}")
        if on:
            self._cms_checked.add(item)
        else:
            self._cms_checked.discard(item)

    def _cms_check_all(self, on: bool):
        def rec(node=""):
            for c in self.cms_folders.get_children(node):
                self._cms_set_check(c, on)
                rec(c)
        rec()

    def _cms_clear_log(self):
        self.cms_log.configure(state="normal")
        self.cms_log.delete("1.0", "end")
        self.cms_log.configure(state="disabled")

    def _cms_test(self):
        from ..parser import cms_download as cms
        if self._cms_running:
            return
        creds = self._cms_creds()
        if not creds:
            return
        host, user, pwd = creds
        self._cms_running = True
        self.cms_test_btn.config(state="disabled", text=t("cms.testing"))
        self._cms_log(f'{t("cms.testing_conn")} {host}')

        def log(m):
            self.master.after(0, lambda: self._cms_log(m))

        def work():
            ok, msg = cms.test_connection(host, user, pwd, self.cms_auth.get(), log=log)
            self.master.after(0, lambda: self._cms_test_done(ok, msg))

        threading.Thread(target=work, daemon=True).start()

    def _cms_test_done(self, ok: bool, msg: str):
        self._cms_running = False
        self.cms_test_btn.config(state="normal", text=t("cms.test"))
        self._cms_log("--- " + msg.replace("\n", " | "))
        if ok:
            messagebox.showinfo(t("app.title"), msg)
        else:
            messagebox.showerror(t("app.title"), msg)

    def _cms_pick_out(self):
        p = filedialog.askdirectory(title=t("cms.pick_target"))
        if p:
            self.cms_out.set(p)

    def _cms_log(self, msg: str):
        self.cms_log.configure(state="normal")
        self.cms_log.insert("end", msg + "\n")
        self.cms_log.see("end")
        self.cms_log.configure(state="disabled")

    # ------------------------------------------------ geri yükleme sayfası
    def _build_restore_tab(self, parent):
        """Göç paketlerini HEDEF CMS'e yükleyen sayfa.

        Kaynak sihirbazından AYRI durur, çünkü hedef başka bir sistemdir:
        aynı bağlantı alanlarını paylaşmak "yanlışlıkla kaynağa yazma"
        riskini getirirdi.
        """
        wrap = ttk.Frame(parent, padding=(th.SP_4, th.SP_3))
        wrap.pack(fill="both", expand=True)
        # Düğme ve ilerleme satırları AĞIRLIKSIZ: Tk yalnız ağırlıklı
        # satırları küçültür, böylece kısa ekranda da hep görünür kalırlar.
        # CMS sayfasıyla AYNI DÜZEN: paket listesi ile iş kaydı arasında
        # sürüklenebilir bir ayraç. Grid ağırlığı denendi ve yetmedi — ağırlık
        # yalnız ARTAN yeri paylaştırdığı için doğal boyu büyük olan taraf
        # alanı yiyordu ve iş kaydı ince bir şeride düşüyordu.
        wrap.rowconfigure(0, weight=0)                 # bağlantı + klasör
        wrap.rowconfigure(1, weight=1, minsize=160)    # ayraçlı gövde
        wrap.rowconfigure(2, weight=0)                 # bilgi satırı
        wrap.rowconfigure(3, weight=0)                 # ilerleme — hep görünür
        wrap.rowconfigure(4, weight=0)                 # düğmeler — hep görünür
        wrap.columnconfigure(0, weight=1)

        ust = ttk.Frame(wrap)
        ust.grid(row=0, column=0, sticky="ew")
        ust.columnconfigure(1, weight=1)
        ttk.Label(ust, text=t("restore.intro"), style="Muted.TLabel",
                  wraplength=900, justify="left").grid(
            row=0, column=0, columnspan=4, sticky="w", pady=(0, th.SP_3))

        kutu = ttk.LabelFrame(ust, text=t("restore.target"))
        kutu.grid(row=1, column=0, columnspan=4, sticky="ew")
        kutu.columnconfigure(1, weight=1)
        kutu.columnconfigure(3, weight=1)
        self.res_host = tk.StringVar(value=self.cms_host.get()
                                     if hasattr(self, "cms_host") else "")
        self.res_user = tk.StringVar()
        self.res_pass = tk.StringVar()
        self.res_auth = tk.StringVar(value="secEnterprise")
        ttk.Label(kutu, text=t("cms.host")).grid(row=0, column=0, sticky="w",
                                                 padx=th.SP_3, pady=th.SP_2)
        ttk.Entry(kutu, textvariable=self.res_host).grid(
            row=0, column=1, sticky="ew", padx=(0, th.SP_4))
        ttk.Label(kutu, text=t("cms.user")).grid(row=0, column=2, sticky="w")
        ttk.Entry(kutu, textvariable=self.res_user).grid(
            row=0, column=3, sticky="ew", padx=(0, th.SP_3))
        ttk.Label(kutu, text=t("cms.password")).grid(
            row=1, column=0, sticky="w", padx=th.SP_3, pady=(0, th.SP_2))
        ttk.Entry(kutu, textvariable=self.res_pass, show="•").grid(
            row=1, column=1, sticky="ew", padx=(0, th.SP_4))
        ttk.Label(kutu, text=t("cms.auth")).grid(row=1, column=2, sticky="w")
        ttk.Combobox(kutu, textvariable=self.res_auth, state="readonly",
                     values=("secEnterprise", "secWinAD", "secLDAP",
                             "secSAPR3")).grid(
            row=1, column=3, sticky="ew", padx=(0, th.SP_3), pady=(0, th.SP_2))

        satir = ttk.Frame(ust)
        satir.grid(row=2, column=0, columnspan=4, sticky="ew",
                   pady=(th.SP_3, th.SP_2))
        satir.columnconfigure(1, weight=1)
        ttk.Label(satir, text=t("restore.folder")).grid(row=0, column=0,
                                                        sticky="w")
        self.res_dir = tk.StringVar()
        ttk.Entry(satir, textvariable=self.res_dir).grid(
            row=0, column=1, sticky="ew", padx=th.SP_2)
        ttk.Button(satir, text=t("common.browse"),
                   command=self._restore_pick_dir).grid(row=0, column=2)
        ttk.Button(satir, text=t("restore.scan"),
                   command=self._restore_scan).grid(row=0, column=3,
                                                    padx=(th.SP_2, 0))

        self.res_bolme = ttk.PanedWindow(wrap, orient="vertical")
        self.res_bolme.grid(row=1, column=0, sticky="nsew",
                            pady=(th.SP_2, th.SP_2))
        tabf = ttk.Frame(self.res_bolme)
        tabf.rowconfigure(0, weight=1)
        tabf.columnconfigure(0, weight=1)
        kolon = ("sira", "dosya", "klasor", "boyut", "durum")
        self.res_tree = ttk.Treeview(tabf, columns=kolon, show="headings",
                                     selectmode="browse")
        for anahtar, basl, gen, hiza in (
                ("sira", t("restore.col_order"), 40, "e"),
                ("dosya", t("restore.col_file"), 330, "w"),
                ("klasor", t("restore.col_folder"), 300, "w"),
                ("boyut", t("restore.col_size"), 90, "e"),
                ("durum", t("restore.col_status"), 160, "w")):
            self.res_tree.heading(anahtar, text=basl)
            # Dosya adlari uzun ("17_Web Intelligence Samples__Resources"),
            # klasor yollari da oyle: ikisi de esnesin, yoksa kirpiliyor.
            self.res_tree.column(anahtar, width=gen, anchor=hiza,
                                 stretch=(anahtar in ("dosya", "klasor")))
        self.res_tree.grid(row=0, column=0, sticky="nsew")
        rvs = ttk.Scrollbar(tabf, orient="vertical",
                            command=self.res_tree.yview)
        self.res_tree.configure(yscrollcommand=rvs.set)
        rvs.grid(row=0, column=1, sticky="ns")
        th.tag_tables(self.res_tree)

        self.res_note = ttk.Label(wrap, text="", style="Muted.TLabel",
                                  wraplength=900, justify="left")
        self.res_note.grid(row=2, column=0, sticky="w", pady=(0, th.SP_2))

        act = ttk.Frame(wrap)
        act.grid(row=4, column=0, sticky="ew")
        self.res_overwrite = tk.BooleanVar(value=True)
        self.res_btn = ttk.Button(act, text=t("restore.start"),
                                  style="Accent.TButton",
                                  command=self._restore_start, state="disabled")
        self.res_btn.pack(side="left")
        self.res_stop_btn = ttk.Button(act, text=t("restore.stop"),
                                       command=self._restore_stop,
                                       state="disabled")
        self.res_stop_btn.pack(side="left", padx=(th.SP_2, 0))
        ttk.Checkbutton(act, text=t("restore.overwrite"),
                        variable=self.res_overwrite).pack(side="left",
                                                          padx=(th.SP_4, 0))
        self.res_prog = ttk.Progressbar(wrap, mode="determinate")
        self.res_prog.grid(row=3, column=0, sticky="ew", pady=(0, th.SP_2))

        logf = ttk.Frame(self.res_bolme)
        logf.rowconfigure(1, weight=1)
        logf.columnconfigure(0, weight=1)
        ttk.Label(logf, text=t("cms.joblog").upper(),
                  style="Kicker.TLabel").grid(row=0, column=0, sticky="w",
                                              pady=(0, th.SP_1))
        self.res_log = tk.Text(logf, height=8, wrap="none",
                               font=("Consolas", 9), bg=th.BG,
                               fg=th.NEUTRAL_800, relief="flat",
                               highlightthickness=1,
                               highlightbackground=th.DIVIDER,
                               padx=th.SP_3, pady=th.SP_2)
        lvs = ttk.Scrollbar(logf, orient="vertical", command=self.res_log.yview)
        self.res_log.configure(yscrollcommand=lvs.set)
        self.res_log.grid(row=1, column=0, sticky="nsew")
        lvs.grid(row=1, column=1, sticky="ns")
        self.res_log.configure(state="disabled")

        # Liste 2, iş kaydı 3 pay: paket listesi genelde kısa (10–60 satır),
        # iş kaydı ise saatlerce akar. Ayraç yine de kullanıcının elinde.
        self.res_bolme.add(tabf, weight=2)
        self.res_bolme.add(logf, weight=3)

        self._res_running = False
        self._res_packages = []
        self._res_sash_elle = False
        self.res_bolme.bind("<ButtonRelease-1>",
                            lambda _e: setattr(self, "_res_sash_elle", True))
        self._sash_planla("res", lambda: self._res_sash_yerlestir(0))
        parent.bind("<Destroy>", self._sash_isleri_iptal, add="+")

    def _res_sash_yerlestir(self, satir_sayisi: int):
        """Ayracı paket sayısına göre yerleştirir.

        5 paketlik bir göçte tabloya yarım ekran vermek boşa yer demek; 300
        paketlikte de iş kaydına yer kalmamalı. Satır başına ~22 px, tavan
        pencerenin yarısı.
        """
        if getattr(self, "_res_sash_elle", False):
            return
        bolme = getattr(self, "res_bolme", None)
        if bolme is None or not bolme.winfo_exists():
            return
        bolme.update_idletasks()
        toplam = bolme.winfo_height()
        if toplam < 160:
            return
        istenen = 46 + max(1, satir_sayisi) * 22      # başlık + satırlar
        try:
            bolme.sashpos(0, max(110, min(istenen, int(toplam * 0.55))))
        except tk.TclError:
            pass

    def _restore_log(self, msg: str):
        self.res_log.configure(state="normal")
        self.res_log.insert("end", msg + "\n")
        self.res_log.see("end")
        self.res_log.configure(state="disabled")

    def _restore_pick_dir(self):
        yol = filedialog.askdirectory(title=t("restore.folder"))
        if yol:
            self.res_dir.set(yol)
            self._restore_scan()

    def _restore_scan(self):
        """Klasördeki paketleri YÜKLEME SIRASINA dizip gösterir."""
        from ..parser import cms_restore as geri
        yol = self.res_dir.get().strip()
        for i in self.res_tree.get_children():
            self.res_tree.delete(i)
        self._res_packages = geri.scan_packages(yol) if yol else []
        if not self._res_packages:
            self.res_note.configure(text=t("restore.none"))
            self.res_btn.config(state="disabled")
            self._res_sash_yerlestir(0)
            return
        toplam = sum(p.size for p in self._res_packages)
        for p in self._res_packages:
            self.res_tree.insert(
                "", "end", iid=p.filename,
                values=(p.order, p.filename, p.label,
                        f"{p.size / 1048576:.2f} MB", p.status))
        bilgi = t("restore.found") % (len(self._res_packages),
                                      toplam / 1048576)
        if not any(p.is_skeleton for p in self._res_packages):
            bilgi += "\n" + t("restore.no_skeleton")
        self.res_note.configure(text=bilgi)
        self.res_btn.config(state="normal")
        self._res_sash_yerlestir(len(self._res_packages))

    def _restore_stop(self):
        if not self._res_running:
            return
        self._res_running = False
        self.res_stop_btn.config(state="disabled", text=t("restore.stopping"))
        self._restore_log("--- " + t("restore.stop_requested"))

    def _restore_start(self):
        """Onay alır ve yüklemeyi arka planda başlatır."""
        import threading
        from ..parser import cms_download as cms
        if self._res_running or not self._res_packages:
            return
        host = self.res_host.get().strip()
        user = self.res_user.get().strip()
        if not host or not user:
            messagebox.showinfo(t("app.title"), t("cms.need_host_user"))
            return
        if not cms.find_lcm_cli():
            messagebox.showerror(t("app.title"),
                                 cms.lcm_environment_status()[1])
            return
        # HEDEF SİSTEM DEĞİŞİYOR — indirmeden farklı olarak bu işlem karşı
        # tarafa YAZIYOR. Kullanıcıya nereye yazacağımızı açıkça soruyoruz.
        if not messagebox.askyesno(
                t("restore.confirm_title"),
                t("restore.confirm") % (len(self._res_packages), host)):
            return

        self._res_running = True
        self.res_btn.config(state="disabled")
        self.res_stop_btn.config(state="normal", text=t("restore.stop"))
        self.res_prog.config(maximum=len(self._res_packages), value=0)
        threading.Thread(target=self._restore_work,
                         args=(host, user, self.res_pass.get(),
                               self.res_auth.get(), self.res_dir.get().strip()),
                         daemon=True).start()

    def _restore_work(self, host, user, pwd, auth, indir):
        from ..parser import cms_restore as geri

        def log(m):
            self.master.after(0, self._restore_log, m)

        def prog(done, total, _ad):
            self.master.after(0, self._restore_progress, done, total)

        try:
            res = geri.run_import(host, user, pwd, auth, indir,
                                  self._res_packages, resume=True,
                                  overwrite=self.res_overwrite.get(),
                                  progress=prog, log=log,
                                  cancel=lambda: not self._res_running)
        except Exception as exc:                      # noqa: BLE001
            res = geri.ImpResult(indir=indir, message=str(exc))
        self.master.after(0, self._restore_finish, res)

    def _restore_progress(self, done, total):
        self.res_prog.config(maximum=max(total, 1), value=done)
        for p in self._res_packages:
            if self.res_tree.exists(p.filename):
                self.res_tree.set(p.filename, "durum",
                                  p.status + (f" — {p.note}" if p.note else ""))

    def _restore_finish(self, res):
        self._res_running = False
        self.res_btn.config(state="normal")
        self.res_stop_btn.config(state="disabled", text=t("restore.stop"))
        self._restore_progress(len(self._res_packages),
                               len(self._res_packages))
        self._restore_log("--- " + (res.message or ""))
        if res.report_path:
            self._restore_log(t("restore.report") % res.report_path)
        self._set_status(res.message or "")

    def _cms_creds(self):
        """(host, user, pwd) — eksikse mesaj gösterip None döndürür."""
        host = self.cms_host.get().strip()
        user = self.cms_user.get().strip()
        pwd = self.cms_pass.get()
        if not host or not user:
            messagebox.showinfo(t("app.title"), t("cms.need_host_user"))
            return None
        if not self.cms_env_ok:
            from ..parser import cms_download as cms
            messagebox.showerror(t("app.title"), cms.lcm_environment_status()[1])
            return None
        return host, user, pwd

    def _cms_fetch_folders(self):
        from ..parser import cms_download as cms
        if self._cms_running:
            return
        creds = self._cms_creds()
        if not creds:
            return
        host, user, pwd = creds
        self._cms_running = True
        self.cms_folders.delete(*self.cms_folders.get_children())
        self._cms_checked.clear()
        self._cms_log(t("cms.fetching"))

        def log(m):
            self.master.after(0, lambda: self._cms_log(m))

        def work():
            res = cms.list_folders(cms=host, user=user, password=pwd,
                                   auth=self.cms_auth.get(), log=log)
            self.master.after(0, lambda: self._cms_folders_done(res))

        threading.Thread(target=work, daemon=True).start()

    def _cms_folders_done(self, res):
        self._cms_running = False
        if not res.ok:
            self._cms_log("--- " + res.message)
            messagebox.showerror(t("app.title"), res.message)
            return
        # Hiyerarşik ağaç: yol öneklerine göre üst düğüme yerleştir
        self.cms_folder_infos = list(res.folders)
        self._cms_item_info = {}
        node_by_path: dict[str, str] = {}
        for f in sorted(res.folders, key=lambda x: x.path):
            parent_path = f.path.rsplit("/", 1)[0] if "/" in f.path else ""
            parent = node_by_path.get(parent_path, "")
            leaf = f.path.split("/")[-1]
            item = self.cms_folders.insert(
                parent, "end", text=f"{self.CHK_OFF} {leaf}",
                values=(f.count,), open=(f.depth == 0))
            node_by_path[f.path] = item
            self._cms_item_info[item] = f
        self._cms_log(f'--- {len(res.folders)} {t("cms.folders_listed")}')
        self._cms_show_step(2)

    def _cms_start(self):
        from ..parser import cms_download as cms
        if self._cms_running:
            return
        creds = self._cms_creds()
        if not creds:
            return
        host, user, pwd = creds
        outdir = self.cms_out.get().strip()
        if not outdir:
            messagebox.showinfo(t("app.title"), t("cms.need_target"))
            return
        # Doğrudan göçte LCMBIAR üretilmez ama hedef CMS şart; eksikse iş
        # saatlerce koştuktan sonra değil, ŞİMDİ dursun.
        if self.cms_method.get() == "gocd":
            if not (self.cms_goc_thost.get().strip()
                    and self.cms_goc_tuser.get().strip()):
                messagebox.showinfo(t("app.title"), t("cms.goc_need_target"))
                return
            # Kaynak = hedef: yapıştırma hatasına karşı AÇIK ONAY (varsayılan
            # Hayır). Karar burada, ana iş parçacığında verilir.
            from ..parser import cms_migrate as _mig
            self._cms_allow_same = False        # her başlatmada yeniden sorulur
            if _mig.ayni_sistem_mi(host, self.cms_goc_thost.get()):
                if not messagebox.askyesno(
                        t("app.title"),
                        t("cms.same_system") % self.cms_goc_thost.get().strip(),
                        icon="warning", default="no"):
                    return
                self._cms_allow_same = True

        info = getattr(self, "_cms_item_info", {})
        sel = [info[i] for i in self._cms_checked if i in info]
        scope = (f'{len(sel)} {t("cms.scope_folders")}' if sel
                 else t("cms.scope_all"))

        self._cms_running = True
        self._cms_show_step(3)
        self.cms_btn.config(state="disabled", text=t("cms.downloading"))
        self.cms_stop_btn.config(state="normal")
        self.cms_analyze_btn.config(state="disabled")
        self.cms_prog.config(value=0, maximum=100)
        self._cms_log(f'{t("cms.export_start")} {host} → {outdir}  ({scope})')

        def prog(done, total, name):
            self.master.after(0, lambda: self._cms_progress(done, total, name))

        def log(m):
            self.master.after(0, lambda: self._cms_log(m))

        top_val = self.cms_top.get()
        max_objects = 0 if top_val == t("cms.unlimited") else int(top_val)

        yontem = self.cms_method.get()
        if yontem == "direct":
            self._cms_log(t("cms.method_direct_start")
                          % (self.cms_threads.get(), self.cms_batch.get(),
                             self.cms_pause.get()))

        def work():
            if yontem == "direct":
                res = cms.download(
                    cms=host, user=user, password=pwd, auth=self.cms_auth.get(),
                    outdir=outdir, folders=sel or None,
                    batch=self.cms_batch.get(), pause_ms=self.cms_pause.get(),
                    incremental=self.cms_incremental.get(),
                    threads=self.cms_threads.get(), progress=prog, log=log,
                    cancel=lambda: not self._cms_running)
            elif yontem in ("goc", "gocd"):
                res = self._cms_goc_work(host, user, pwd, outdir, sel, prog, log)
            else:
                res = cms.export_lcmbiar(
                    cms=host, user=user, password=pwd, auth=self.cms_auth.get(),
                    outdir=outdir, folders=sel or None,
                    include_dependencies=self.cms_deps.get(),
                    max_objects=max_objects, progress=prog, log=log,
                    cancel=lambda: not self._cms_running)
            self.master.after(0, lambda: self._cms_finish(res))

        threading.Thread(target=work, daemon=True).start()

    def _cms_plan_only(self):
        """CMS'i tarar, planı çıkarır ve gösterir — HİÇBİR ŞEY İNDİRMEZ.

        Kullanıcı 16.12.2026: "o klasör ve obje analizi indirme esnasında
        değil ayrı bir buton olarak bağımsız yapılabilmeli."

        Önceden tarama yalnız göç başlatılınca yapılıyordu; "önce bir bakayım"
        demenin yolu, iptal edeceğini bile bile indirmeyi başlatmaktı.

        Plan penceresinde "Başlat"a basılırsa göç buradan devam eder — iki
        ayrı tarama yapmaya gerek kalmaz.
        """
        if self._cms_running:
            return
        creds = self._cms_creds()
        if not creds:
            return
        host, user, pwd = creds
        info = getattr(self, "_cms_item_info", {})
        sel = [info[i] for i in self._cms_checked if i in info]

        self._cms_running = True
        self._cms_show_step(3)
        self.cms_plan_btn.config(state="disabled")
        self.cms_btn.config(state="disabled")
        self.cms_stop_btn.config(state="normal")
        self.cms_prog.config(value=0, maximum=100)
        self._cms_log(t("cms.plan_only") + " — " + host)

        def log(m):
            self.master.after(0, lambda: self._cms_log(m))

        def work():
            from ..parser import cms_migrate as mig
            agac = mig.read_tree(host, user, pwd, self.cms_auth.get(), log=log,
                                 cancel=lambda: not self._cms_running)
            if not agac.ok:
                r = mig.MigResult(outdir="")
                r.message = agac.message
                self.master.after(0, lambda: self._cms_finish(r))
                return
            log("--- " + agac.message)
            chunk = self.cms_goc_chunk.get() or 10 ** 9
            paketler = mig.plan_packages(
                agac.folders, skeleton=self.cms_goc_skeleton.get(),
                max_per_package=chunk,
                include_schedules=self.cms_goc_schedules.get(),
                skip_system=not self.cms_goc_system.get(),
                orphans=agac.orphans,
                only_paths=[f.path for f in sel] if sel else None)
            icerik = [p for p in paketler if p.kind in mig.ICERIK_TURLERI]
            log(t("cms.goc_planned") % (len(paketler),
                                        sum(p.expected for p in icerik)))
            onayli = self._cms_plan_onayi(paketler, agac)
            if onayli is None:
                r = mig.MigResult(outdir="")
                r.ok = True
                r.message = t("cms.plan_cancelled")
                self.master.after(0, lambda: self._cms_finish(r))
                return
            # "Başlat"a basıldı: taramayı tekrarlamadan göçü sürdür.
            outdir = self.cms_out.get().strip()
            if not outdir:
                r = mig.MigResult(outdir="")
                r.message = t("cms.need_target")
                self.master.after(0, lambda: self._cms_finish(r))
                return

            def prog(done, total, name):
                self.master.after(0,
                                  lambda: self._cms_progress(done, total, name))

            if self.cms_goc_target.get():
                if not (self.cms_goc_thost.get().strip()
                        and self.cms_goc_tuser.get().strip()):
                    r = mig.MigResult(outdir=outdir)
                    r.message = t("cms.goc_need_target")
                    self.master.after(0, lambda: self._cms_finish(r))
                    return
                res = mig.run_direct(
                    (host, user, pwd, self.cms_auth.get()),
                    (self.cms_goc_thost.get().strip(),
                     self.cms_goc_tuser.get().strip(),
                     self.cms_goc_tpass.get(), self.cms_goc_tauth.get()),
                    outdir, onayli,
                    overwrite=self.cms_goc_overwrite.get(),
                    allow_same=getattr(self, "_cms_allow_same", False),
                    resume=True, progress=prog, log=log,
                    cancel=lambda: not self._cms_running)
            else:
                res = mig.run_export(host, user, pwd, self.cms_auth.get(),
                                     outdir, onayli, resume=True,
                                     progress=prog, log=log,
                                     cancel=lambda: not self._cms_running)
            if res.report_path:
                log(t("cms.goc_report") % res.report_path)
            self.master.after(0, lambda: self._cms_finish(res))

        threading.Thread(target=work, daemon=True).start()

    def _cms_stop(self):
        """Çalışan indirmeyi durdurur.

        `_cms_running = False` yapmak yetiyor: ağaç taraması ve paket döngüsü
        bu bayrağı `cancel` olarak soruyor. Paket döngüsü saniyede bir baktığı
        için çalışan lcm_cli de kesiliyor ve yarım kalan paket siliniyor —
        yarım dosya bırakılsa sonraki çalıştırma onu tamamlanmış sanardı.
        """
        if not self._cms_running:
            return
        self._cms_running = False
        self.cms_stop_btn.config(state="disabled", text=t("cms.stopping"))
        self._cms_log("--- " + t("cms.stop_requested"))

    def _cms_plan_onayi(self, paketler, agac):
        """Göç planını gösterir ve kullanıcının onayını bekler.

        İŞÇİ İŞ PARÇACIĞINDAN çağrılır. Tkinter yalnız ana iş parçacığından
        sürülebildiği için pencere `after` ile orada açılır; işçi bir Event
        üzerinde bekler. Dönüş: True = başlat, False = vazgeç.

        NEDEN: kullanıcı "önce bize bir plan çıkarsa onu görsek çok iyi olur,
        planı gördükten sonra onay vererek başlatalım" dedi. Göç saatler
        sürebilen ve sunucuda yer tüketen bir iş; neyin ineceğini görmeden
        başlatmak pahalı bir kumar.
        """
        import threading as _th
        sonuc = {"secim": None}
        bitti = _th.Event()

        def ac():
            try:
                sonuc["secim"] = self._cms_plan_penceresi(paketler, agac)
            finally:
                bitti.set()

        self.master.after(0, ac)
        bitti.wait()
        return sonuc["secim"]

    @staticmethod
    def _plan_tur(p) -> str:
        """Paketin tür rozeti: «Sistem», «Kişisel» ya da boş.

        Kişisel önce gelir: ``User Folders/...`` altındaki her şey zaten sistem
        listesindedir, ama kullanıcıya «kişisel klasör» demek çok daha anlaşılır.
        """
        if getattr(p, "folder_kind", "") == "FavoritesFolder" \
                or p.label.startswith("User Folders/"):
            return t("cms.plan_type_personal")
        if getattr(p, "system_reason", ""):
            return t("cms.plan_type_system")
        return ""

    def _cms_plan_penceresi(self, paketler, agac):
        """Plan penceresini kurar ve kapanana kadar bekler (ana iş parçacığı).

        Dönüş: onaylanan paket listesi, ya da vazgeçildiyse ``None``.

        Kullanıcı 16.12.2026'da şunu sordu: "bu cms klasörü ismi
        webintelligence olanlar ne? onları nasıl hariç tutabiliriz? ayırmaya
        yarayan bir buton eklemek mümkün mü?" — bu yüzden her satır tek tek
        işaretlenebilir ve sistem/kişisel klasörler tek düğmeyle elenir.
        """
        from ..parser import cms_migrate as mig
        secilebilir = [p for p in paketler if p.filename]
        icerik = [p for p in paketler if p.kind in mig.ICERIK_TURLERI]
        tum_nesne = sum(p.expected for p in icerik)
        atlanan = [p for p in paketler if p.kind == "atlanan" and p.note]

        win = tk.Toplevel(self.master)
        win.title(t("cms.plan_title"))
        win.transient(self.master)
        # Pencere ekrandan büyük olmasın — v1.8.3'te öğrenilen ders.
        g = min(1040, win.winfo_screenwidth() - 80)
        y = min(700, win.winfo_screenheight() - 120)
        win.geometry(f"{g}x{y}")
        win.minsize(min(720, g), min(420, y))

        dis = ttk.Frame(win, padding=(th.SP_6, th.SP_4))
        dis.pack(fill="both", expand=True)
        dis.columnconfigure(0, weight=1)
        dis.rowconfigure(4, weight=1)          # tablo büyür

        ttk.Label(dis, text=t("cms.plan_title"), font=th.f_head(15)).grid(
            row=0, column=0, sticky="w")
        ozet_lbl = ttk.Label(dis, style="Muted.TLabel")
        ozet_lbl.grid(row=1, column=0, sticky="w", pady=(0, th.SP_3))

        # --- araç çubuğu: toplu seçim + süzme -------------------------------
        arac = ttk.Frame(dis)
        arac.grid(row=2, column=0, sticky="ew", pady=(0, th.SP_2))
        suzgec = tk.StringVar()

        # --- paket tablosu ---
        gov = ttk.Frame(dis)
        gov.grid(row=4, column=0, sticky="nsew")
        gov.rowconfigure(0, weight=1)
        gov.columnconfigure(0, weight=1)
        sut = ("al", "sira", "dosya", "klasor", "tur", "nesne")
        tv = ttk.Treeview(gov, columns=sut, show="headings", selectmode="none")
        for s, baslik, en, hiza, esne in (
                ("al", t("cms.plan_col_pick"), 44, "center", False),
                ("sira", "#", 44, "center", False),
                ("dosya", t("cms.plan_col_file"), 250, "w", True),
                ("klasor", t("cms.plan_col_folder"), 330, "w", True),
                ("tur", t("cms.plan_col_type"), 80, "center", False),
                ("nesne", t("cms.plan_col_count"), 70, "e", False)):
            tv.heading(s, text=baslik)
            tv.column(s, width=en, anchor=hiza, stretch=esne)
        tv.tag_configure("sistem", foreground=th.NEUTRAL_600)
        tv.tag_configure("kapali", foreground=th.NEUTRAL_400)

        # order -> paket, order -> seçili mi
        secili = {p.order: True for p in secilebilir}
        satir = {}                                   # order -> item id

        def ozeti_yenile():
            sec = [p for p in icerik if secili.get(p.order)]
            ozet = t("cms.plan_selected") % (
                len(sec), sum(p.expected for p in sec),
                len(icerik), tum_nesne)
            if agac is not None and getattr(agac, "orphans", None):
                ozet += " · " + t("cms.plan_orphans") % len(agac.orphans)
            ozet_lbl.config(text=ozet)
            basla_btn.config(state=("normal" if sec else "disabled"))

        def satiri_ciz(p):
            it = satir.get(p.order)
            if not it:
                return
            on = secili.get(p.order, True)
            etiketler = []
            if not on:
                etiketler.append("kapali")
            elif self._plan_tur(p):
                etiketler.append("sistem")
            tv.item(it, tags=tuple(etiketler))
            tv.set(it, "al", self.CHK_ON if on else self.CHK_OFF)

        def doldur():
            tv.delete(*tv.get_children())
            satir.clear()
            ara = suzgec.get().strip().lower()
            for p in secilebilir:
                if ara and ara not in (p.label + " " + p.filename).lower():
                    continue
                satir[p.order] = tv.insert("", "end", values=(
                    "", p.order, p.filename, p.label, self._plan_tur(p),
                    p.expected if p.kind in mig.ICERIK_TURLERI else ""))
                satiri_ciz(p)
            ozeti_yenile()

        def tikla(event):
            if tv.identify_region(event.x, event.y) in ("heading", "separator"):
                return None
            it = tv.identify_row(event.y)
            if not it:
                return None
            try:
                o = int(tv.set(it, "sira"))
            except ValueError:
                return None
            # İSKELETİ KAPATMAYA İZİN VERİLİYOR ama uyarı var: bazı göçlerde
            # hedefte ağaç zaten kuruludur ve yalnız içerik taşınır.
            secili[o] = not secili.get(o, True)
            for p in secilebilir:
                if p.order == o:
                    satiri_ciz(p)
                    break
            ozeti_yenile()
            return "break"

        tv.bind("<Button-1>", tikla)

        def hepsi(on: bool):
            for p in secilebilir:
                secili[p.order] = on
                satiri_ciz(p)
            ozeti_yenile()

        def tur_ele(rozet: str):
            """Rozeti eşleşen satırları kapatır (iskelete dokunmaz)."""
            for p in secilebilir:
                if p.kind != "iskelet" and self._plan_tur(p) == rozet:
                    secili[p.order] = False
                    satiri_ciz(p)
            ozeti_yenile()

        ttk.Button(arac, text=t("cms.plan_all"),
                   command=lambda: hepsi(True)).pack(side="left")
        ttk.Button(arac, text=t("cms.plan_none"),
                   command=lambda: hepsi(False)).pack(side="left",
                                                      padx=(th.SP_2, 0))
        ttk.Button(arac, text=t("cms.plan_drop_system"),
                   command=lambda: tur_ele(t("cms.plan_type_system"))).pack(
            side="left", padx=(th.SP_4, 0))
        ttk.Button(arac, text=t("cms.plan_drop_personal"),
                   command=lambda: tur_ele(t("cms.plan_type_personal"))).pack(
            side="left", padx=(th.SP_2, 0))
        ttk.Label(arac, text=t("cms.plan_filter")).pack(side="left",
                                                        padx=(th.SP_4, th.SP_2))
        ara_kutu = ttk.Entry(arac, textvariable=suzgec, width=24)
        ara_kutu.pack(side="left")
        suzgec.trace_add("write", lambda *_: doldur())

        ttk.Label(dis, style="Muted.TLabel", wraplength=g - 80, justify="left",
                  text=t("cms.plan_system_hint")).grid(
            row=3, column=0, sticky="w", pady=(0, th.SP_2))

        sb = ttk.Scrollbar(gov, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")

        # --- atlananlar ---
        if atlanan:
            kac = sum(len(p.note.split("\n")) for p in atlanan)
            ttk.Label(dis, style="Muted.TLabel",
                      text=t("cms.plan_skipped") % kac).grid(
                row=5, column=0, sticky="w", pady=(th.SP_2, 0))

        ttk.Label(dis, style="Muted.TLabel", wraplength=g - 80, justify="left",
                  text=t("cms.plan_hint")).grid(row=6, column=0, sticky="w",
                                                pady=(th.SP_2, th.SP_3))

        # --- düğmeler: ağırlıksız satır, her zaman görünür ---
        karar = {"secim": None}
        alt = ttk.Frame(dis)
        alt.grid(row=7, column=0, sticky="ew")

        def basla():
            # Seçilmeyen paketleri listeden ÇIKARMAK yerine "atlandi" olarak
            # bırakmıyoruz: rapor ve devam-etme durumu dosya adına bakıyor,
            # listede kalan her satır bir iş demek. Elenen satırlar bilgi
            # amaçlı rapora yazılsın diye ayrı bir nota dönüştürülür.
            karar["secim"] = [p for p in paketler
                              if not p.filename or secili.get(p.order, True)]
            win.destroy()

        def vazgec():
            karar["secim"] = None
            win.destroy()

        def kaydet():
            from ..parser import cms_migrate as mig
            yol = filedialog.asksaveasfilename(
                parent=win, defaultextension=".md",
                initialfile="GOC-PLANI.md",
                filetypes=[("Markdown", "*.md")])
            if not yol:
                return
            try:
                with open(yol, "w", encoding="utf-8") as f:
                    f.write(mig.plan_markdown(
                        [p for p in paketler
                         if not p.filename or secili.get(p.order, True)]))
                messagebox.showinfo(t("app.title"), yol, parent=win)
            except OSError as e:
                messagebox.showerror(t("app.title"), str(e), parent=win)

        basla_btn = ttk.Button(alt, text=t("cms.plan_start"),
                               style="Accent.TButton", command=basla)
        basla_btn.pack(side="left")
        ttk.Button(alt, text=t("cms.plan_cancel"), command=vazgec).pack(
            side="left", padx=(th.SP_2, 0))
        ttk.Button(alt, text=t("cms.plan_save"), command=kaydet).pack(
            side="right")

        doldur()
        win.protocol("WM_DELETE_WINDOW", vazgec)
        win.grab_set()
        win.wait_window()
        return karar["secim"]

    def _cms_goc_work(self, host, user, pwd, outdir, sel, prog, log):
        """Göç: ağacı oku → paketleri planla → sırayla üret. Tek başlatma.

        Klasör seçimi yapılmışsa YALNIZ o klasörler paketlenir; hiç seçim
        yoksa tüm CMS taranır (asıl kullanım bu).
        """
        from ..parser import cms_migrate as mig

        log(t("cms.goc_reading_tree"))
        agac = mig.read_tree(host, user, pwd, self.cms_auth.get(), log=log,
                             cancel=lambda: not self._cms_running)
        if not agac.ok:
            r = mig.MigResult(outdir=outdir)
            r.message = agac.message
            return r
        log("--- " + agac.message)

        chunk = self.cms_goc_chunk.get() or 10 ** 9     # 0 = bölme
        paketler = mig.plan_packages(
            agac.folders, skeleton=self.cms_goc_skeleton.get(),
            max_per_package=chunk,
            include_schedules=self.cms_goc_schedules.get(),
            skip_system=not self.cms_goc_system.get(),
            orphans=agac.orphans,
            only_paths=[f.path for f in sel] if sel else None)
        icerik = [p for p in paketler if p.kind in mig.ICERIK_TURLERI]
        if not icerik:
            r = mig.MigResult(outdir=outdir)
            r.message = t("cms.goc_nothing")
            return r
        log(t("cms.goc_planned") % (len(paketler),
                                    sum(p.expected for p in icerik)))
        for p in paketler:
            log(f"   {p.filename}   {p.label}")

        # ONAY KAPISI — kullanıcı planı görmeden indirme başlamaz.
        # Dönüş artık evet/hayır değil, KULLANICININ SEÇTİĞİ paket listesi:
        # sistem ve kişisel klasörler plan ekranından elenebiliyor.
        onayli = self._cms_plan_onayi(paketler, agac)
        if onayli is None:
            r = mig.MigResult(outdir=outdir)
            r.message = t("cms.plan_cancelled")
            return r
        paketler = onayli
        elenen = len(icerik) - len(
            [p for p in paketler if p.kind in mig.ICERIK_TURLERI])
        if elenen > 0:
            log(t("cms.goc_dropped") % elenen)

        if self.cms_goc_target.get():
            # DOĞRUDAN HEDEFE: yerele LCMBIAR inmez, disk şişmez.
            hedef = (self.cms_goc_thost.get().strip(),
                     self.cms_goc_tuser.get().strip(),
                     self.cms_goc_tpass.get(),
                     self.cms_goc_tauth.get())
            res = mig.run_direct(
                (host, user, pwd, self.cms_auth.get()), hedef, outdir,
                paketler, overwrite=self.cms_goc_overwrite.get(),
                allow_same=getattr(self, "_cms_allow_same", False),
                resume=True, progress=prog, log=log,
                cancel=lambda: not self._cms_running)
        else:
            res = mig.run_export(host, user, pwd, self.cms_auth.get(), outdir,
                                 paketler, resume=True, progress=prog, log=log,
                                 cancel=lambda: not self._cms_running)
        if res.report_path:
            log(t("cms.goc_report") % res.report_path)
        return res

    def _cms_method_changed(self):
        """Yalnız seçili yöntemin gövdesi açık kalsın, diğerleri katlansın."""
        yontem = self.cms_method.get()
        # GÖVDELERİ KATLA. Üç açıklama + iki ayar bloğu aynı anda duruyordu;
        # kutu 725 px istiyor, kısa ekranda her şey kaydırmaya kalıyordu.
        for deger, govde in getattr(self, "_cms_yontem_govde", {}).items():
            if deger == yontem:
                if not govde.winfo_manager():
                    govde.pack(fill="x", padx=(th.SP_4, 0))
            else:
                govde.pack_forget()
        # Gizlemek yetmez: gövdeyi tekrar açtığımızda kontroller kullanılabilir
        # olmalı, kapalıyken de klavyeyle gezilemez olmalı.
        self._cms_set_enabled(self.cms_speed, yontem == "direct")
        self._cms_set_enabled(self.cms_goc_opts, yontem == "goc")
        if hasattr(self, "cms_gocd_opts"):
            self._cms_set_enabled(self.cms_gocd_opts, yontem == "gocd")
        # "Doğrudan göç" artık kendi başına bir yöntem; bayrağı radyodan
        # TÜRET. Tek doğruluk kaynağı radyo olsun diye kutu kaldırıldı.
        if hasattr(self, "cms_goc_target"):
            self.cms_goc_target.set(yontem == "gocd")
        # Düğme ne yaptığını söylesin: doğrudan göçte hiçbir şey İNMEZ.
        # "İndir" yazan bir düğme, kullanıcının bu özelliği hiç bulamamasının
        # sebeplerinden biriydi.
        if hasattr(self, "cms_btn"):
            self.cms_btn.config(text=t("cms.move") if yontem == "gocd"
                                else t("cms.download"))
        # Yöntem değişince ayarların boyu da değişiyor; ayraç ona uysun.
        if hasattr(self, "cms_bolme"):
            self._sash_planla("cms", self._cms_sash_yerlestir)

    @staticmethod
    def _cms_set_enabled(container, on: bool):
        """Çerçevedeki girdileri (etiketler hariç) etkinleştirir/söndürür."""
        for w in container.winfo_children():
            try:
                w.configure(state="normal" if on else "disabled")
            except tk.TclError:
                pass                      # etiketlerin ve çerçevelerin state'i yok
            if w.winfo_children():
                WebiInspectorApp._cms_set_enabled(w, on)

    def _cms_progress(self, done: int, total: int, name: str):
        if total:
            self.cms_prog.config(maximum=total, value=done)
        self._set_status(f'{t("status.downloading")} {name}', done, total)

    def _cms_finish(self, res):
        self._cms_running = False
        self.cms_btn.config(state="normal", text=t("cms.download"))
        if hasattr(self, "cms_stop_btn"):
            self.cms_stop_btn.config(state="disabled", text=t("cms.stop"))
        if hasattr(self, "cms_plan_btn"):
            self.cms_plan_btn.config(state="normal")
        self._cms_log("--- " + res.message)
        if not res.ok:
            self._show_error_strip(res.message)
        if res.errors:
            self._cms_log(f'({len(res.errors)} {t("cms.errors_above")})')
        self._set_status(res.message)
        if res.ok:
            # Doğrudan göçte yerele hiçbir paket inmez; "indirilen klasörü
            # analiz et" düğmesi orada boş bir klasörü açmaya çalışırdı.
            dogrudan = (self.cms_method.get() == "gocd")
            yer = getattr(res, "outdir", "")
            if yer and not dogrudan:
                self._cms_downloaded_dir = yer
                self.cms_analyze_btn.config(state="normal")
            messagebox.showinfo(t("app.title"), res.message)
        else:
            messagebox.showerror(t("app.title"), res.message)

    def _cms_analyze(self):
        d = getattr(self, "_cms_downloaded_dir", "")
        if d:
            self.path_var.set(d)
            self._show_analysis()
            self._analyze()

    # ==================================================== Proje (File menüsü)
    def _project_new(self):
        if self.result and not messagebox.askyesno(
                t("app.title"), t("dlg.new_project_confirm")):
            return
        self._project_path = None
        self._reset()
        self._show_analysis()
        self.master.title(t("app.title") + " — (yeni proje)")
        self._set_status(t("status.ready"))

    def _project_data(self) -> dict:
        """Projede saklanan bilgiler (kimlik bilgisi ASLA yazılmaz).

        Analiz sonucunun TAMAMI da gömülür; proje açıldığında kaynak dosyalara
        gerek kalmadan tablo/ağaç/universe listesi yeniden kurulur.
        """
        from ..parser.serialize import result_to_dict
        return {
            "version": 2,
            "source_path": self.path_var.get().strip(),
            "analysis": result_to_dict(self.result) if self.result else None,
            "cms": {
                "host": self.cms_host.get().strip(),
                "user": self.cms_user.get().strip(),
                "auth": self.cms_auth.get(),
                "outdir": self.cms_out.get().strip(),
                "top": self.cms_top.get(),
                "dependencies": bool(self.cms_deps.get()),
            },
            "view": {
                "page": self.v_page.get(),
                "filters": self.v_show_filters.get(),
            },
        }

    # --- son açılan projeler (kalıcı) --------------------------------
    _RECENT_KEY = "recent_projects"
    _RECENT_MAX = 8

    def _recent_list(self) -> list:
        from ..parser import settings as _st
        raw = _st.load().get(self._RECENT_KEY) or []
        return [p for p in raw if isinstance(p, str) and os.path.exists(p)]

    def _recent_add(self, path: str):
        from ..parser import settings as _st
        yeni = [path] + [p for p in self._recent_list()
                         if os.path.normcase(p) != os.path.normcase(path)]
        data = _st.load()
        data[self._RECENT_KEY] = yeni[:self._RECENT_MAX]
        _st.save(data)
        _st.reload()
        self._refresh_recent_menu()

    def _refresh_recent_menu(self):
        m = getattr(self, "m_recent", None)
        if m is None:
            return
        m.delete(0, "end")
        son = self._recent_list()
        if not son:
            m.add_command(label=t("menu.file.recent_empty"), state="disabled")
            return
        for p in son:
            m.add_command(label=os.path.basename(p),
                          command=lambda q=p: self._project_load(q))
        m.add_separator()
        m.add_command(label=t("menu.file.recent_clear"), command=self._recent_clear)

    def _recent_clear(self):
        from ..parser import settings as _st
        data = _st.load()
        data[self._RECENT_KEY] = []
        _st.save(data)
        _st.reload()
        self._refresh_recent_menu()

    def _default_project_name(self) -> str:
        """Analiz edilen kaynaktan makul bir dosya adı türetir."""
        kaynak = (self.path_var.get() or "").strip()
        if kaynak:
            ad = os.path.splitext(os.path.basename(kaynak.rstrip(r"\/")))[0]
            if ad:
                return ad + ".wiproj"
        return "analiz.wiproj"

    def _project_save(self):
        path = getattr(self, "_project_path", None)
        if not path:
            return self._project_save_as()
        self._project_write(path)

    def _project_save_as(self):
        path = filedialog.asksaveasfilename(
            title=t("dlg.save_project"), defaultextension=".wiproj",
            filetypes=[(t("dlg.project_type"), "*.wiproj"), (t("dlg.all_files"), "*.*")],
            initialfile=self._default_project_name())
        if path:
            self._project_write(path)

    def _project_write(self, path: str):
        import json
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self._project_data(), f, ensure_ascii=False, indent=1)
            self._project_path = path
            self._recent_add(path)
            self.master.title(t("app.title") + " — " + os.path.basename(path))
            n = len(self.result.all_objects) if self.result else 0
            self._set_status(
                f'{t("dlg.project_saved")} {path}'
                + (f"  ({len(self.result.reports)} rapor, {n} nesne dahil)"
                   if n else "  (analiz sonucu yok)"))
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(t("app.title"), f"Proje kaydedilemedi:\n{exc}")

    def _project_open(self):
        path = filedialog.askopenfilename(
            title=t("dlg.open_project"),
            filetypes=[(t("dlg.project_type"), "*.wiproj"), (t("dlg.all_files"), "*.*")])
        if path:
            self._project_load(path)

    def _project_load(self, path: str):
        """Bir .wiproj dosyasını açar (menüden ya da son açılanlardan)."""
        import json
        if not os.path.exists(path):
            messagebox.showerror(t("app.title"),
                                 t("dlg.project_open_failed") + "\n" + path)
            self._refresh_recent_menu()
            return
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(t("app.title"), f'{t("dlg.project_open_failed")}\n{exc}')
            return
        self._project_path = path
        self._recent_add(path)
        self.master.title(t("app.title") + " — " + os.path.basename(path))
        self.path_var.set(data.get("source_path", ""))
        c = data.get("cms", {})
        self.cms_host.set(c.get("host", ""))
        self.cms_user.set(c.get("user", ""))
        self.cms_auth.set(c.get("auth", "secEnterprise"))
        self.cms_out.set(c.get("outdir", ""))
        self.cms_top.set(c.get("top", "500"))
        self.cms_deps.set(bool(c.get("dependencies", False)))
        v = data.get("view", {})
        # Gömülü analiz sonucunu geri yükle (kaynak dosyalara gerek kalmadan)
        analysis = data.get("analysis")
        if analysis:
            from ..parser.serialize import dict_to_result
            try:
                self._on_result(dict_to_result(analysis))
                self._set_status(
                    f'{t("dlg.project_opened")} {os.path.basename(path)} — '
                    f'{len(self.result.reports)} {t("summary.reports")}, '
                    f'{len(self.result.all_objects)} {t("summary.objects")}')
            except Exception as exc:  # noqa: BLE001
                messagebox.showwarning(
                    t("app.title"), f'{t("dlg.analysis_load_failed")}\n{exc}')
                analysis = None
        self.v_page.set(v.get("page", "objects"))
        self._show_selected_page()
        if not analysis:
            self._set_status(f'{t("dlg.project_opened")} {path}')
            src = self.path_var.get().strip()
            if src and os.path.exists(src) and messagebox.askyesno(
                    t("app.title"), t("dlg.project_no_analysis")):
                self._analyze()

    def _store_save(self):
        """Analizi ortak anlık görüntü deposuna (SQLite) yazar.

        Buradaki menü öğesi eskiden işlevsiz bir "Paylaş" yer tutucusuydu.
        Depo geldiğine göre paylaşmanın karşılığı bu: sonuç ortak bir dosyaya
        tarihli olarak yazılır; ekipteki herkes okuyabilir, karşılaştırabilir
        ve SQL ile sorgulayabilir.
        """
        from tkinter import simpledialog
        if self.result is None:
            messagebox.showinfo(t("app.title"), t("dlg.project_no_analysis"))
            return
        yol = filedialog.asksaveasfilename(
            title=t("menu.file.store"), defaultextension=".db",
            filetypes=[("Lineage deposu", "*.db"), (t("dlg.all_files"), "*.*")],
            initialfile="lineage.db", confirmoverwrite=False)
        if not yol:
            return
        etiket = simpledialog.askstring(t("menu.file.store"),
                                        t("store.label_prompt"),
                                        parent=self.master) or ""
        from ..parser import lint as _lint
        from ..store import open_store, save_snapshot
        self._set_status(t("store.saving"))
        self.update_idletasks()
        try:
            ix = self.tab_impact.index()
            conn = open_store(yol)
            try:
                sid = save_snapshot(conn, self.result, ix,
                                    _lint.check(self.result, ix) if ix else None,
                                    label=etiket)
            finally:
                conn.close()
        except Exception as exc:  # noqa: BLE001
            self._set_status(t("status.ready"))
            messagebox.showerror(t("app.title"),
                                 "%s\n%s" % (t("store.failed"), exc))
            return
        self._set_status(t("status.ready"))
        messagebox.showinfo(t("app.title"), t("store.saved") % (sid, yol))

    def _on_exit(self):
        self.master.destroy()

    # ====================================================== Edit menüsü
    def _edit_lcmbiar(self):
        from .lcmbiar_editor import open_editor
        open_editor(self.master, self)

    def _rename_file(self):
        path = filedialog.askopenfilename(
            title=t("dlg.rename_pick"),
            filetypes=[("WebI / BIAR", "*.wid *.biar *.lcmbiar"),
                       (t("dlg.all_files"), "*.*")])
        if not path:
            return
        from tkinter import simpledialog
        cur = os.path.basename(path)
        new = simpledialog.askstring(t("app.title"), t("dlg.rename_prompt"),
                                     initialvalue=cur, parent=self.master)
        if not new or new == cur:
            return
        target = os.path.join(os.path.dirname(path), new)
        if os.path.exists(target):
            messagebox.showerror(t("app.title"), t("dlg.rename_exists"))
            return
        try:
            os.rename(path, target)
            self._set_status(f'{t("dlg.renamed")} {cur} → {new}')
            messagebox.showinfo(t("app.title"), f'{t("dlg.renamed")}\n{new}')
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(t("app.title"), f'{t("dlg.rename_failed")}\n{exc}')

    # ====================================================== Settings menüsü
    def _change_language(self):
        """Dili değiştirir ve arayüzü yeniden kurar (tüm metinler güncellensin).

        Analiz sonucu, seçili sayfa ve CMS form değerleri korunur.
        """
        from ..parser import settings as st

        lang = self.v_lang.get()
        if lang == get_language():
            return
        set_language(lang)
        data = st.load().copy()
        data["language"] = lang
        st.save(data)

        # Korunacak durum
        state = {
            "result": self.result,
            "path": self.path_var.get(),
            "page": self.v_page.get(),
            "project_path": getattr(self, "_project_path", None),
            "cms": {
                "host": self.cms_host.get(), "user": self.cms_user.get(),
                "auth": self.cms_auth.get(), "outdir": self.cms_out.get(),
                "top": self.cms_top.get(), "deps": self.cms_deps.get(),
            },
        }
        master = self.master
        self.destroy()                       # eski arayüzü kaldır
        new = WebiInspectorApp(master)       # yeni dille yeniden kur
        new.path_var.set(state["path"])
        c = state["cms"]
        new.cms_host.set(c["host"]); new.cms_user.set(c["user"])
        new.cms_auth.set(c["auth"]); new.cms_out.set(c["outdir"])
        new.cms_top.set(c["top"]); new.cms_deps.set(c["deps"])
        new._project_path = state["project_path"]
        if state["result"]:
            new._on_result(state["result"])
        if state["page"] and state["page"] != "home":
            new.v_page.set(state["page"])
            new._show_selected_page()

    def _open_settings(self):
        from .settings_dialog import open_settings
        open_settings(self.master, on_saved=self._on_settings_saved)

    def _on_settings_saved(self):
        """Yollar değişince CMS sekmesindeki ortam durumunu tazeler."""
        from ..parser import cms_download as cms, settings as st
        st.reload()
        ok, msg = cms.lcm_environment_status()
        self.cms_env_ok = ok
        if hasattr(self, "cms_env_label"):
            self.cms_env_label.configure(
                text=("✓ " if ok else "⚠ ") + msg.replace("\n", "   ·   "),
                bg=th.ACCENT_100 if ok else th.NEUTRAL_100,
                fg=th.ACCENT_800 if ok else th.NEUTRAL_800,
                highlightbackground=th.ACCENT_300 if ok else th.DIVIDER)
        # Varsayılan indirme klasörü ayarlandıysa ve alan boşsa doldur
        d = st.get("export_dir")
        if d and not self.cms_out.get().strip():
            self.cms_out.set(d)
        self._set_status(t("status.settings_updated"))

    def _open_unimap(self):
        from ..parser import unimap
        p = unimap.map_path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if not os.path.exists(p):
            with open(p, "w", encoding="utf-8") as f:
                f.write("{\n}\n")
        try:
            os.startfile(p)  # noqa: S606
        except Exception:
            messagebox.showinfo(t("app.title"), f'{t("menu.settings.unimap")}\n{p}')

    def _show_env_info(self):
        from ..parser import cms_download as cms
        lcm_ok, lcm_msg = cms.lcm_environment_status()
        sdk_ok, sdk_msg = cms.environment_status()
        messagebox.showinfo(t("app.title"),
                            f"LCM CLI: {'✓' if lcm_ok else '✗'}\n{lcm_msg}\n\n"
                            f"BOE SDK: {'✓' if sdk_ok else '✗'}\n{sdk_msg}")

    def _make_tree_toolbar(self, parent, tree: ttk.Treeview):
        """Ağaç sekmelerinin üstüne 'Tümünü Genişlet / Daralt' çubuğu ekler."""
        bar = ttk.Frame(parent)
        bar.grid(row=0, column=0, columnspan=2, sticky="w", padx=6, pady=(6, 4))
        ttk.Button(bar, text=t("tree.expand_all"),
                   command=lambda: self._expand_tree(tree)).pack(side="left")
        ttk.Button(bar, text=t("tree.collapse_all"),
                   command=lambda: self._collapse_tree(tree)).pack(
            side="left", padx=(6, 0))

    def _make_report_tree(self, parent) -> ttk.Treeview:
        tree = ttk.Treeview(parent, columns=("info",), show="tree headings")
        tree.heading("#0", text=t("tree.col.main"))
        tree.heading("info", text=t("tree.col.detail"))
        tree.column("#0", width=460, stretch=True)
        tree.column("info", width=360, stretch=True)
        tree.tag_configure("measure", foreground=th.MEASURE_FG)
        tree.tag_configure("dim", foreground=th.TEXT)
        tree.tag_configure("filter", foreground=th.NEUTRAL_700)
        tree.tag_configure("tab", foreground=th.ACCENT_700)
        vs = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vs.set)
        self._make_tree_toolbar(parent, tree)
        tree.grid(row=1, column=0, sticky="nsew")
        vs.grid(row=1, column=1, sticky="ns")
        parent.rowconfigure(1, weight=1)
        parent.columnconfigure(0, weight=1)
        tree.bind("<<TreeviewOpen>>", self._on_report_tree_open)
        return tree

    def _make_universe_tree(self, parent) -> ttk.Treeview:
        tree = ttk.Treeview(parent, columns=("info",), show="tree headings")
        tree.heading("#0", text=t("tree.uni.main"))
        tree.heading("info", text=t("tree.uni.count"))
        tree.column("#0", width=520, stretch=True)
        tree.column("info", width=300, stretch=True)
        vs = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vs.set)
        self._make_tree_toolbar(parent, tree)
        tree.grid(row=1, column=0, sticky="nsew")
        vs.grid(row=1, column=1, sticky="ns")
        parent.rowconfigure(1, weight=1)
        parent.columnconfigure(0, weight=1)
        return tree

    def _expand_tree(self, tree: ttk.Treeview):
        """Ağaçtaki tüm düğümleri açar (rapor ağacında tembel düğümleri doldurur)."""
        if tree is getattr(self, "report_tree", None) and self._lazy_queries:
            for node, entry in list(self._lazy_queries.items()):
                if tree.exists(node):
                    self._populate_query_node(node, entry)
            self._lazy_queries = {}

        def rec(item):
            tree.item(item, open=True)
            for c in tree.get_children(item):
                rec(c)

        for c in tree.get_children(""):
            rec(c)

    def _collapse_tree(self, tree: ttk.Treeview):
        def rec(item):
            tree.item(item, open=False)
            for c in tree.get_children(item):
                rec(c)

        for c in tree.get_children(""):
            rec(c)

    # -------------------------------------------------------------- statusbar
    def _build_statusbar(self):
        self.status_var = tk.StringVar()
        self.statusbar = StatusBar(self.main)
        self.statusbar.pack(fill="x", side="bottom")

    def _set_status(self, text: str, done: int | None = None,
                    total: int | None = None, right: str = ""):
        """Durum metni + (varsa) ilerleme çubuğu ve sayaç."""
        self.status_var.set(text)
        if hasattr(self, "statusbar"):
            self.statusbar.set_status(text, done, total, right)

    def _show_error_strip(self, msg: str):
        """Hatayı durum çubuğunun üstünde kırmızı şeritte tutar."""
        if hasattr(self, "statusbar"):
            self.statusbar.show_error(msg)

    # ----------------------------------------------------------------- events
    def _pick_file(self):
        path = filedialog.askopenfilename(
            title=t("dlg.pick_file"),
            filetypes=[("WebI / BIAR", "*.wid *.biar *.lcmbiar"),
                       ("Web Intelligence", "*.wid"),
                       ("BIAR/LCMBIAR", "*.biar *.lcmbiar"),
                       (t("dlg.all_files"), "*.*")],
        )
        if path:
            self.path_var.set(path)
            self._set_status(t("status.selected"))

    def _pick_folder(self):
        path = filedialog.askdirectory(
            title=t("dlg.pick_folder"))
        if path:
            self.path_var.set(path)
            self._set_status(t("status.selected"))

    def _analyze(self):
        path = self.path_var.get().strip().strip('"')
        if not path:
            messagebox.showinfo(t("app.title"), t("dlg.no_path"))
            return
        if not os.path.exists(path):
            messagebox.showerror(t("app.title"), f'{t("dlg.path_missing")}\n{path}')
            return
        self._set_status(t("status.analyzing"))
        self.master.config(cursor="watch")
        self.update_idletasks()

        def report_progress(done: int, total: int):
            self.master.after(
                0, lambda: self._set_status(t("status.analyzing"), done, total))

        def work():
            try:
                res = analyze_path(path, progress=report_progress)
            except Exception as exc:  # noqa: BLE001
                # NOT: `except ... as exc` bloğu biterken Python `exc` adını siler.
                # Lambda sonradan (Tk ana döngüsünde) çalıştığı için adı serbest
                # değişken olarak yakalamak NameError verir; varsayılan argümanla
                # şimdi bağlıyoruz.
                self.master.after(0, lambda e=exc: self._on_error(e))
                return
            self.master.after(0, lambda: self._on_result(res))

        threading.Thread(target=work, daemon=True).start()

    def _reset(self):
        """Uygulamayı açılış durumuna döndürür: yol, sonuçlar ve filtreler temizlenir."""
        self.path_var.set("")
        self.result = None
        self._sort_key = None
        self._sort_reverse = False
        self.search_var.set("")
        for var in self.col_filter_vars.values():
            var.set("")
        self.tree.delete(*self.tree.get_children())
        self.report_tree.delete(*self.report_tree.get_children())
        self.uni_tree.delete(*self.uni_tree.get_children())
        self._lazy_queries = {}
        self.summary_var.set("")
        self._refresh_notes()
        for key, title, _w in COLUMNS:
            self.tree.heading(key, text=t(title))
        self.v_page.set("objects")
        self._show_selected_page()
        self._set_status(t("status.ready"))

    def _schedule_refresh(self):
        """Arama kutusunda yazarken tabloyu her tuşta değil, kısa gecikmeyle yeniler."""
        if self._search_after is not None:
            try:
                self.after_cancel(self._search_after)
            except Exception:
                pass
        self._search_after = self.after(250, self._refresh_all_views)

    def _on_error(self, exc: Exception):
        self.master.config(cursor="")
        self._set_status(t("status.error"))
        self._show_error_strip(f'{t("dlg.analysis_error")} {exc}')
        messagebox.showerror(t("app.title"), f'{t("dlg.analysis_error")}\n{exc}')

    def _on_result(self, res: AnalysisResult):
        self.master.config(cursor="")
        self.result = res
        # Analiz bitince analiz sekmeleri görünür olsun (CMS-only moddan dönüş)
        if res.all_objects or res.universe_defs:
            self._show_analysis()
        self._refresh_summary()
        self._refresh_table()
        self._refresh_report_tree()
        self._refresh_universe_tree()
        self._refresh_universe_defs()
        self._refresh_schema_page()
        self._refresh_df_page()
        self.tab_impact.set_result(res)
        self._refresh_notes()
        n = len(res.all_objects)
        self._set_status(f'{len(res.reports)} {t("summary.reports")} · {n} {t("summary.objects")}')
        if not res.all_objects:
            # Rapor yok ama universe varsa (yalnız-universe arşivi) boş sayfa
            # göstermek yanıltıcı olur — doğrudan Universe'ler sayfasına geç.
            self.v_page.set("universes" if res.universe_defs else "notes")
            self._show_selected_page()

    # ----------------------------------------------------------- data helpers
    def _filtered_objects(self) -> list[WebiObject]:
        if not self.result:
            return []
        search = self.search_var.get().strip().lower()
        # Boş olmayan sütun filtreleri: {WebiObject alanı: aranan terim}
        col_terms = {
            COL_ATTR[key]: var.get().strip().lower()
            for key, var in self.col_filter_vars.items()
            if var.get().strip()
        }
        out = []
        for o in self.result.all_objects:
            if search:
                hay = (o.folder + o.report_name + o.query_name + o.name
                       + o.qualification + o.data_type + o.aggregation
                       + o.universe + o.description).lower()
                if search not in hay:
                    continue
            ok = True
            for attr, term in col_terms.items():
                if term not in (getattr(o, attr) or "").lower():
                    ok = False
                    break
            if ok:
                out.append(o)
        return out

    def _filtered_structure(self):
        """Filtreye uyan yapı: [(rapor, [(sorgu, [nesneler])])].

        Rapor Ağacı ve Universe Özeti sayfaları da bu yapıdan kurulur; böylece
        filtreler üç analiz sayfasında da aynı şekilde geçerli olur.
        """
        if not self.result:
            return []
        keep = {id(o) for o in self._filtered_objects()}
        out = []
        for r in self.result.reports:
            qs = []
            for q in r.queries:
                objs = [o for o in q.objects if id(o) in keep]
                if objs:
                    qs.append((q, objs))
            if qs or (r.error and not keep):
                out.append((r, qs))
        return out

    def _refresh_all_views(self):
        """Filtre değişince analiz sayfalarını ve özet şeridini yeniler."""
        self._refresh_summary()
        self._refresh_table()
        self._refresh_report_tree()
        self._refresh_universe_tree()

    def _refresh_summary(self):
        if not self.result:
            self.summary.clear()
            return
        objs = self.result.all_objects
        dims = sum(1 for o in objs if o.qualification == DIMENSION)
        meas = sum(1 for o in objs if o.qualification == MEASURE)
        nq = sum(len(r.queries) for r in self.result.reports)
        n_filters = sum(1 for v in self.col_filter_vars.values() if v.get().strip())
        if self.search_var.get().strip():
            n_filters += 1
        self.summary.update_values(
            reports=len(self.result.reports), queries=nq,
            universes=len(self.result.universes), objects=len(objs),
            dimensions=dims, measures=meas, filters=n_filters or "—")
        if hasattr(self, "sidebar"):
            defs = getattr(self.result, "universe_defs", None) or []
            self.sidebar.set_count("objects", len(objs))
            self.sidebar.set_count("tree", len(self.result.reports))
            self.sidebar.set_count("universe", len(self.result.universes))
            self.sidebar.set_count("universes", len(defs))
            self.sidebar.set_count("notes", len(self.result.notes or []))

    def _refresh_table(self):
        if not hasattr(self, "tree"):
            return
        objs = self._filtered_objects()
        # Sıralamayı Python verisinde yap (widget'tan tek tek okumak çok yavaş)
        if self._sort_key:
            attr = COL_ATTR[self._sort_key]
            objs.sort(key=lambda o: (getattr(o, attr) or "").lower(),
                      reverse=self._sort_reverse)
        self.tree.delete(*self.tree.get_children())
        insert = self.tree.insert
        for i, o in enumerate(objs):
            vals = (o.folder, o.report_name, o.query_name, o.name,
                    o.qualification, o.universe)
            if o.qualification == MEASURE:
                tags = ("measure",)
            elif i % 2:
                tags = ("odd",)
            else:
                tags = ()
            insert("", "end", values=vals, tags=tags)
        # başlıklarda sıralama yönü göstergesi
        for key, title, _w in COLUMNS:
            arrow = ""
            if key == self._sort_key:
                arrow = "  ▲" if not self._sort_reverse else "  ▼"
            self.tree.heading(key, text=t(title) + arrow)
        self._set_status(f'{len(objs)} {t("status.showing")}')

    def _sort_by(self, key: str):
        if self._sort_key == key:
            self._sort_reverse = not self._sort_reverse
        else:
            self._sort_key = key
            self._sort_reverse = False
        self._refresh_table()

    def _refresh_report_tree(self):
        """Rapor ağacını kurar. Sorgu nesneleri, ağaç büyük olduğunda hızlı kalması
        için TEMBEL yüklenir (düğüm ilk açıldığında doldurulur)."""
        tv = self.report_tree
        tv.delete(*tv.get_children())
        self._lazy_queries = {}
        if not self.result:
            return
        struct = self._filtered_structure()
        single = len(struct) == 1
        for r, qs in struct:
            n_obj = sum(len(o) for _q, o in qs)
            info = r.error or f'{len(qs)} {t("tree.queries_count")} · {n_obj} {t("tree.objects_count")}'
            if r.folder:
                info = f"📁 {r.folder}   ·   {info}"
            rid = tv.insert("", "end", text=f"📄 {r.name}", values=(info,), open=single)
            if r.error:
                continue
            # Rapor sekmeleri: genişletilince alt alta listelenir (+/-)
            if r.report_tabs:
                tabs_node = tv.insert(rid, "end",
                                     text=f'{t("tree.report_tabs")} ({len(r.report_tabs)})',
                                     values=("",), open=False)
                for tab in r.report_tabs:
                    tv.insert(tabs_node, "end", text=f"• {tab}", values=("",), tags=("tab",))
            # Sorgular: nesneler tembel yüklenir (filtrelenmiş liste ile)
            for q, objs in qs:
                d = sum(1 for o in objs if o.qualification != MEASURE)
                m = len(objs) - d
                info = f"{q.universe}   ({d} dim / {m} me)"
                qid = tv.insert(rid, "end", text=f"🔎 {q.name}", values=(info,), open=False)
                # tembel yükleme için yer tutucu (düğümü genişletilebilir gösterir)
                tv.insert(qid, "end", text="…")
                self._lazy_queries[qid] = (q, objs)

    def _on_report_tree_open(self, _event=None):
        """Bir sorgu düğümü açıldığında filtrelerini ve nesnelerini (tembel) doldurur.

        Açılan düğüm `focus()` ile bulunur — çünkü <<TreeviewOpen>> tetiklendiğinde
        düğümün 'open' durumu henüz 1'e set edilmemiş olabilir (o yüzden item(...,'open')
        kontrolüne güvenilmez); ama odak (focus) açılan düğüme taşınmıştır.
        """
        tv = self.report_tree
        node = tv.focus()
        entry = self._lazy_queries.pop(node, None)
        if entry is not None:
            self._populate_query_node(node, entry)
            return
        # Yedek: odak açılan düğümde değilse, açık durumdaki tembel düğümleri doldur
        for n, ent in list(self._lazy_queries.items()):
            if tv.exists(n) and tv.item(n, "open"):
                self._lazy_queries.pop(n, None)
                self._populate_query_node(n, ent)

    def _populate_query_node(self, node, entry):
        """Bir sorgu düğümünün altına filtreleri ve (filtrelenmiş) nesnelerini koyar."""
        q, objs = entry
        tv = self.report_tree
        tv.delete(*tv.get_children(node))  # yer tutucu "…" kaldırılır
        # Filtreler: genişletilince filtrede kullanılan objeler ayrı ayrı listelenir
        if q.filters:
            fnode = tv.insert(node, "end", text=f'{t("tree.filters")} ({len(q.filters)})',
                             values=("",), open=False)
            for f in q.filters:
                tv.insert(fnode, "end", text=f"• {f}", values=(t("tree.filter_cond"),),
                         tags=("filter",))
        for o in objs:
            icon = "📏" if o.qualification == MEASURE else "🔹"
            tag = "measure" if o.qualification == MEASURE else "dim"
            detail = o.data_type + (f" / {o.aggregation}" if o.aggregation else "")
            if o.description:
                detail += f"  —  {o.description}"
            tv.insert(node, "end", text=f"{icon} {o.name}", values=(detail,), tags=(tag,))

    def _refresh_universe_tree(self):
        tv = self.uni_tree
        tv.delete(*tv.get_children())
        if not self.result:
            return
        # universe -> raporlar -> nesne sayısı (filtreye uyanlardan)
        uni_map: dict[str, dict[str, int]] = {}
        for r, qs in self._filtered_structure():
            for q, objs in qs:
                u = q.universe or "—"
                uni_map.setdefault(u, {}).setdefault(r.name, 0)
                uni_map[u][r.name] += len(objs)
        for u, reps in uni_map.items():
            total = sum(reps.values())
            uid = tv.insert("", "end", text=f"🌐 {u}", values=(f'{total} {t("tree.usage_count")}',), open=True)
            for rep, cnt in reps.items():
                tv.insert(uid, "end", text=f"📄 {rep}", values=(f'{cnt} {t("tree.objects_count")}',))

        # Arşivde universe (.unx) tanımı varsa envanteri de göster
        defs = getattr(self.result, "universe_defs", None)
        if defs:
            root = tv.insert("", "end", text=f'🗄️ {t("uni.inventory")} ({len(defs)})',
                             values=(t("uni.encrypted_note"),), open=False)
            for u in sorted(defs, key=lambda x: x.name.lower()):
                node = tv.insert(root, "end", text=f"🌐 {u.name}",
                                 values=(", ".join(u.connections) or "—",))
                if u.folder:
                    tv.insert(node, "end", text=f'📁 {u.folder}', values=("",))
                if u.data_foundation:
                    tv.insert(node, "end",
                              text=f'🧩 {t("uni.data_foundation")}: {u.data_foundation}',
                              values=("",))
        conns = getattr(self.result, "connections", None)
        if conns:
            cid = tv.insert("", "end", text=f'🔌 {t("uni.connections")} ({len(conns)})',
                            values=("",), open=False)
            for c in conns:
                tv.insert(cid, "end", text=f"• {c}", values=("",))

    def _refresh_notes(self):
        self.notes_text.configure(state="normal")
        self.notes_text.delete("1.0", "end")
        if self.result and self.result.notes:
            self.notes_text.insert("end", "\n\n".join(self.result.notes))
        else:
            self.notes_text.insert("end", t("notes.empty"))
        self.notes_text.configure(state="disabled")

    # ------------------------------------------------------------------ export
    def _export_xlsx(self):
        objs = self._filtered_objects()
        if not objs:
            messagebox.showinfo(t("app.title"), t("dlg.nothing_export"))
            return
        path = filedialog.asksaveasfilename(
            title=t("dlg.save_excel"), defaultextension=".xlsx",
            filetypes=[("Excel", "*.xlsx")],
            initialfile="webi_nesneler.xlsx")
        if not path:
            return
        try:
            export_xlsx(objs, path, self.result)
            self._set_status(f'{t("dlg.excel_saved")} {path}')
            messagebox.showinfo(t("app.title"), f"Excel kaydedildi:\n{path}")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(t("app.title"), f'{t("dlg.excel_error")}\n{exc}')

    def _export_dictionary(self):
        """Devir teslim veri sözlüğü (Word).

        Yüklü bir PowerDesigner modeli varsa iş açıklamaları da girer; yoksa
        belge yalnız zinciri anlatır — model isteyip kullanıcıyı durdurmuyoruz,
        çünkü sözlüğün asıl değeri zincirin kendisinde.
        """
        if self.result is None or not self.result.reports:
            messagebox.showinfo(t("app.title"), t("dlg.nothing_export"))
            return
        path = filedialog.asksaveasfilename(
            title=t("dlg.save_dict"), defaultextension=".docx",
            filetypes=[("Word", "*.docx")], initialfile="veri_sozlugu.docx")
        if not path:
            return
        from .. import reporting
        from ..parser import lineage as L, lint as _lint
        self._set_status(t("dlg.dict_running"))
        self.update_idletasks()
        try:
            ix = L.build_index(self.result)
            model = getattr(getattr(self, "tab_impact", None), "_model", None)
            reporting.export_data_dictionary(
                ix, path, model=model, result=self.result,
                lint_report=_lint.check(self.result, ix))
        except Exception as exc:                      # noqa: BLE001
            self._set_status(t("status.ready"))
            messagebox.showerror(t("app.title"), "%s\n%s" % (t("dlg.dict_error"), exc))
            return
        self._set_status("%s %s" % (t("dlg.dict_saved"), path))
        ek = "" if model is not None else "\n\n" + t("dlg.dict_no_model")
        messagebox.showinfo(t("app.title"),
                            "%s\n%s%s" % (t("dlg.dict_saved"), path, ek))

    def _export_migration(self):
        """Power BI / Tableau göç envanteri."""
        if self.result is None or not self.result.reports:
            messagebox.showinfo(t("app.title"), t("dlg.nothing_export"))
            return
        path = filedialog.asksaveasfilename(
            title=t("dlg.save_migration"), defaultextension=".xlsx",
            filetypes=[("Excel", "*.xlsx")], initialfile="goc_envanteri.xlsx")
        if not path:
            return
        from .. import reporting
        from ..parser import lineage as L, migrate as _migrate
        self._set_status(t("dlg.migration_running"))
        self.update_idletasks()
        try:
            env = _migrate.build(self.result, L.build_index(self.result))
            reporting.export_migration(env, path)
        except Exception as exc:                      # noqa: BLE001
            self._set_status(t("status.ready"))
            messagebox.showerror(t("app.title"),
                                 "%s\n%s" % (t("dlg.migration_error"), exc))
            return
        self._set_status("%s %s" % (t("dlg.migration_saved"), path))
        # Sınırlar ekranda da görünsün: envanterin neyi ölçemediğini
        # kullanıcının dosyayı açmadan önce bilmesi gerekir.
        messagebox.showinfo(
            t("app.title"), "%s\n%s\n\n%s\n\n%s" % (
                t("dlg.migration_saved"), path, env.summary(),
                "\n\n".join("• " + c for c in env.caveats)))

    def _export_csv(self):
        objs = self._filtered_objects()
        if not objs:
            messagebox.showinfo(t("app.title"), t("dlg.nothing_export"))
            return
        path = filedialog.asksaveasfilename(
            title=t("dlg.save_csv"), defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
            initialfile="webi_nesneler.csv")
        if not path:
            return
        try:
            export_csv(objs, path)
            self._set_status(f'{t("dlg.csv_saved")} {path}')
            messagebox.showinfo(t("app.title"), f"CSV kaydedildi:\n{path}")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(t("app.title"), f'{t("dlg.csv_error")}\n{exc}')


def main():
    root = tk.Tk()
    WebiInspectorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
