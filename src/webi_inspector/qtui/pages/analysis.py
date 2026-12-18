"""Analiz sayfası — nesne tablosu, rapor ağacı, universe özeti.

ÜÇ GÖRÜNÜM TEK SÜZGEÇ
    Arama kutusu ve sütun süzgeçleri üç sekmeye de aynı anda uygulanır.
    Kullanıcı süzgeci bir kez kurar, sekmeler arasında gezinirken aynı
    kümeye bakar.

KAYDIRMA
    Sayfa kaydırılabilir ama tablo da kendi içinde kaydırılır. Çelişki yok:
    tablonun en az yüksekliği var, pencere ondan uzunken sayfa hiç kaymaz ve
    tablo boşluğu doldurur; pencere kısaldığında tablo en az boyuna iner ve
    bu kez SAYFA kayar, böylece süzgeç çubuğu da, tablo da erişilebilir
    kalır.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QLineEdit, QSizePolicy, QTabWidget, QTreeWidgetItem, QWidget,
)

from .. import tokens as T
from .. import widgets as W
from ..table import Column, DataTable
from ..trees import BaseTree
from ...parser import DIMENSION, MEASURE
from ...ui.i18n import t

# Sütun anahtarı -> WebiObject alanı (eski arayüzle birebir aynı)
COL_ATTR = {"folder": "folder", "report": "report_name", "query": "query_name",
            "name": "name", "qualification": "qualification",
            "universe": "universe"}


def _columns() -> list[Column]:
    return [
        Column("folder", t("col.folder"), 170, getter=lambda o: o.folder),
        Column("report", t("col.report"), 190,
               getter=lambda o: o.report_name),
        Column("query", t("col.query"), 120, getter=lambda o: o.query_name),
        Column("name", t("col.name"), 230, stretch=True,
               getter=lambda o: o.name),
        Column("qualification", t("col.qualification"), 95,
               getter=lambda o: o.qualification),
        Column("universe", t("col.universe"), 210, stretch=True,
               getter=lambda o: o.universe),
    ]


class AnalysisPage(W.Page):
    """Üç analiz görünümünü ve ortak süzgeci barındırır."""

    SUBPAGES = ("objects", "tree", "universe")

    def __init__(self, on_status: Callable[[str], None] | None = None,
                 on_export: Callable[[str], None] | None = None,
                 parent=None):
        super().__init__(t("page.analysis"), parent=parent)
        self.result = None
        self._on_status = on_status or (lambda _s: None)
        self._on_export = on_export or (lambda _k: None)
        self._lazy: dict[int, tuple] = {}
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(180)
        self._refresh_timer.timeout.connect(self._apply_filters)

        self.add_header_action(
            W.button(t("menu.file.export_xlsx"), "", "export",
                     lambda: self._on_export("xlsx")))
        self.add_header_action(
            W.button(t("menu.file.export_csv"), "ghost", "",
                     lambda: self._on_export("csv")))
        self.btn_source = W.icon_button("eye", t("chrome.hide"),
                                        self._toggle_source, checkable=True)
        self.add_header_action(self.btn_source)

        self._build_source_bar()
        self._build_filters()
        self._build_summary()
        self._build_views()

    # ------------------------------------------------------------ kaynak
    def _build_source_bar(self):
        """İncelenen dosya/klasör ve çözümleme düğmeleri.

        Eski arayüzde bu satır pencerenin tepesinde her sayfada duruyordu ve
        universe tablolarını ekranın altına itiyordu. Artık yalnız kullanıldığı
        sayfada; üstelik katlanabilir, tercih kalıcı.
        """
        box = QWidget(self)
        lay = W.hbox(box, gap=T.SP.sm)
        lay.addWidget(W.label(t("nav.source"), "label"))
        self.source = QLineEdit(box)
        self.source.setPlaceholderText(t("dlg.pick_file"))
        self.source.setClearButtonEnabled(True)
        lay.addWidget(self.source, 1)
        # Kısa adlar: uzun düğme metinleri 900 pikselde satırı taşırıyordu.
        # Tam açıklama ipucunda duruyor.
        self.btn_pick_file = W.button(t("common.file"), "", "file",
                                      tip=t("toolbar.pick_file"))
        self.btn_pick_folder = W.button(t("common.folder"), "", "folder",
                                        tip=t("toolbar.pick_folder"))
        self.btn_analyze = W.button(t("toolbar.analyze"), "primary", "play")
        self.btn_reset = W.button(t("toolbar.reset"), "ghost", "refresh")
        for b in (self.btn_pick_file, self.btn_pick_folder,
                  self.btn_analyze, self.btn_reset):
            lay.addWidget(b)
        self.source_bar = box
        self.add(box)

    def _toggle_source(self):
        hidden = self.btn_source.isChecked()
        self.source_bar.setVisible(not hidden)
        self.btn_source.setToolTip(
            t("chrome.show") if hidden else t("chrome.hide"))
        from ...parser import settings as st
        data = st.load()
        data["ui_chrome_collapsed"] = "1" if hidden else ""
        st.save(data)

    def restore_source_visibility(self):
        from ...parser import settings as st
        hidden = bool(st.get("ui_chrome_collapsed"))
        self.btn_source.setChecked(hidden)
        self.source_bar.setVisible(not hidden)

    # ------------------------------------------------------------- süzgeçler
    def _build_filters(self):
        bar = QWidget(self)
        bl = W.hbox(bar, gap=T.SP.sm)
        self.search = QLineEdit(bar)
        self.search.setPlaceholderText(t("filter.hint"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _s: self._refresh_timer.start())
        bl.addWidget(self.search, 1)

        self.btn_cols = W.button(t("filter.column_filters"), "", "filter",
                                 self._toggle_columns)
        self.btn_cols.setCheckable(True)
        bl.addWidget(self.btn_cols)
        bl.addWidget(W.button(t("common.clear"), "ghost", "",
                              self.clear_filters))
        self.add(bar)

        self.col_box = QWidget(self)
        cl = W.hbox(self.col_box, gap=T.SP.sm)
        self.col_inputs: dict[str, QLineEdit] = {}
        for col in _columns():
            cell = W.vbox(gap=2)
            cell.addWidget(W.label(col.title, "label"))
            box = QLineEdit(self.col_box)
            box.setClearButtonEnabled(True)
            box.textChanged.connect(lambda _s: self._refresh_timer.start())
            cell.addWidget(box)
            self.col_inputs[col.key] = box
            cl.addLayout(cell, 1)
        self.col_box.setVisible(False)
        self.add(self.col_box)

    def _toggle_columns(self):
        self.col_box.setVisible(self.btn_cols.isChecked())

    def clear_filters(self):
        self.search.clear()
        for box in self.col_inputs.values():
            box.clear()
        self._apply_filters()

    # ----------------------------------------------------------------- özet
    def _build_summary(self):
        row = QWidget(self)
        rl = W.hbox(row, gap=T.SP.sm)
        self.badges: dict[str, W.Badge] = {}
        for key, tone in (("reports", "neutral"), ("queries", "neutral"),
                          ("universes", "neutral"), ("objects", "accent"),
                          ("dimensions", "neutral"), ("measures", "measure")):
            b = W.Badge("", tone, row)
            self.badges[key] = b
            rl.addWidget(b)
        self.filter_badge = W.Badge("", "warn", row)
        self.filter_badge.setVisible(False)
        rl.addWidget(self.filter_badge)
        rl.addStretch(1)
        self.summary_row = row
        self.add(row)

    # -------------------------------------------------------------- görünümler
    def _build_views(self):
        self.tabs = QTabWidget(self)
        self.tabs.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        # En az yükseklik: pencere kısaldığında tablo buraya iner ve sayfanın
        # kendi kaydırması devreye girer.
        self.tabs.setMinimumHeight(T.px(260))

        # --- 1) nesne tablosu --------------------------------------------
        self.table = DataTable(
            _columns(),
            tag_of=lambda o: "measure" if o.qualification == MEASURE else "")
        self.tabs.addTab(self.table, t("tab.objects"))

        # --- 2) rapor ağacı ------------------------------------------------
        rep = QWidget(self)
        rl = W.vbox(rep, gap=T.SP.sm, margins=(T.SP.sm, T.SP.sm, T.SP.sm, T.SP.sm))
        rbar = W.hbox(gap=T.SP.sm)
        rbar.addWidget(W.button(t("tree.expand_all"), "ghost", "plus",
                                lambda: self._expand(self.report_tree, True)))
        rbar.addWidget(W.button(t("tree.collapse_all"), "ghost", "minus",
                                lambda: self._expand(self.report_tree, False)))
        rbar.addStretch(1)
        rl.addLayout(rbar)
        self.report_tree = BaseTree([t("tree.col.main"), t("tree.col.detail")],
                                    [420, 340], rep)
        self.report_tree.itemExpanded.connect(self._on_tree_expanded)
        rl.addWidget(self.report_tree, 1)
        self.tabs.addTab(rep, t("tab.tree"))

        # --- 3) universe özeti ---------------------------------------------
        uni = QWidget(self)
        ul = W.vbox(uni, gap=T.SP.sm, margins=(T.SP.sm, T.SP.sm, T.SP.sm, T.SP.sm))
        ubar = W.hbox(gap=T.SP.sm)
        ubar.addWidget(W.button(t("tree.expand_all"), "ghost", "plus",
                                lambda: self._expand(self.uni_tree, True)))
        ubar.addWidget(W.button(t("tree.collapse_all"), "ghost", "minus",
                                lambda: self._expand(self.uni_tree, False)))
        ubar.addStretch(1)
        ul.addLayout(ubar)
        self.uni_tree = BaseTree([t("tree.uni.main"), t("tree.uni.count")],
                                 [480, 280], uni)
        ul.addWidget(self.uni_tree, 1)
        self.tabs.addTab(uni, t("tab.universe"))

        self.add(self.tabs)
        self.body.setStretchFactor(self.tabs, 1)

        self.empty = W.EmptyState("search", t("empty.archive.title"),
                                  t("empty.archive.body"))
        self.add(self.empty)
        self.tabs.setVisible(False)

    def show_subpage(self, key: str):
        if key in self.SUBPAGES:
            self.tabs.setCurrentIndex(self.SUBPAGES.index(key))

    def current_subpage(self) -> str:
        i = self.tabs.currentIndex()
        return self.SUBPAGES[i] if 0 <= i < len(self.SUBPAGES) else "objects"

    @staticmethod
    def _expand(tree: BaseTree, on: bool):
        if on:
            tree.expandAll()
        else:
            tree.collapseAll()

    # ------------------------------------------------------------------ veri
    def set_result(self, result):
        self.result = result
        has = bool(result and result.reports)
        self.tabs.setVisible(has)
        self.empty.setVisible(not has)
        self.summary_row.setVisible(has)
        self._apply_filters()

    # ------------------------------------------------------------- süzme
    def _terms(self) -> tuple[str, dict[str, str]]:
        search = self.search.text().strip().lower()
        cols = {COL_ATTR[k]: v.text().strip().lower()
                for k, v in self.col_inputs.items() if v.text().strip()}
        return search, cols

    def filtered_objects(self) -> list:
        """Süzgece uyan nesneler — dışa aktarma da bunu kullanır."""
        if not self.result:
            return []
        search, col_terms = self._terms()
        out = []
        for o in self.result.all_objects:
            if search:
                hay = (o.folder + o.report_name + o.query_name + o.name
                       + o.qualification + o.data_type + o.aggregation
                       + o.universe + o.description).lower()
                if search not in hay:
                    continue
            if any(term not in (getattr(o, attr) or "").lower()
                   for attr, term in col_terms.items()):
                continue
            out.append(o)
        return out

    def filtered_structure(self) -> list:
        """[(rapor, [(sorgu, [nesne])])] — ağaçlar bundan kurulur."""
        if not self.result:
            return []
        keep = {id(o) for o in self.filtered_objects()}
        out = []
        for r in self.result.reports:
            qs = [(q, [o for o in q.objects if id(o) in keep])
                  for q in r.queries]
            qs = [(q, objs) for q, objs in qs if objs]
            if qs or (r.error and not keep):
                out.append((r, qs))
        return out

    def _apply_filters(self):
        if not self.result:
            self.table.set_rows([])
            self.report_tree.clear()
            self.uni_tree.clear()
            self._refresh_summary([])
            return
        objs = self.filtered_objects()
        self.table.set_rows(objs)
        self._fill_report_tree()
        self._fill_universe_tree()
        self._refresh_summary(objs)
        self._on_status(f"{len(objs)} {t('status.showing')}")

    def _refresh_summary(self, objs: list):
        if not self.result:
            for b in self.badges.values():
                b.setText("")
            return
        allo = self.result.all_objects
        dims = sum(1 for o in allo if o.qualification == DIMENSION)
        meas = sum(1 for o in allo if o.qualification == MEASURE)
        nq = sum(len(r.queries) for r in self.result.reports)
        values = {"reports": (len(self.result.reports), t("summary.reports")),
                  "queries": (nq, t("summary.queries")),
                  "universes": (len(self.result.universes),
                                t("summary.universes")),
                  "objects": (len(allo), t("summary.objects")),
                  "dimensions": (dims, t("summary.dimensions")),
                  "measures": (meas, t("summary.measures"))}
        for key, (n, name) in values.items():
            self.badges[key].setText(f"{n:,}".replace(",", " ") + " " + name)
        search, cols = self._terms()
        n_f = len(cols) + (1 if search else 0)
        self.filter_badge.setVisible(bool(n_f))
        if n_f:
            self.filter_badge.setText(
                f"{len(objs):,}".replace(",", " ") + " " + t("table.filtered"))
        self.set_metric(f"{len(objs):,}".replace(",", " "))

    # --------------------------------------------------------- rapor ağacı
    def _fill_report_tree(self):
        tv = self.report_tree
        tv.clear()
        self._lazy = {}
        struct = self.filtered_structure()
        single = len(struct) == 1
        for r, qs in struct:
            n_obj = sum(len(o) for _q, o in qs)
            info = r.error or (f"{len(qs)} {t('tree.queries_count')} · "
                               f"{n_obj} {t('tree.objects_count')}")
            if r.folder:
                info = f"{r.folder}   ·   {info}"
            node = QTreeWidgetItem(tv, [r.name, info])
            tv.mark_group(node)
            if r.error:
                tv.mark_tone(node, "danger", 1)
                continue
            node.setExpanded(single)
            if r.report_tabs:
                tabs_node = QTreeWidgetItem(
                    node, [f"{t('tree.report_tabs')} ({len(r.report_tabs)})", ""])
                tv.mark_tone(tabs_node, "accent")
                for tab in r.report_tabs:
                    QTreeWidgetItem(tabs_node, [tab, ""])
            for q, objs in qs:
                d = sum(1 for o in objs if o.qualification != MEASURE)
                m = len(objs) - d
                qnode = QTreeWidgetItem(
                    node, [q.name, f"{q.universe}   ({d} dim / {m} me)"])
                # Tembel yükleme: büyük arşivlerde ağacı baştan doldurmak
                # saniyeler sürüyor. Yer tutucu düğüm, oku görünür tutar.
                QTreeWidgetItem(qnode, ["…", ""])
                self._lazy[id(qnode)] = (qnode, q, objs)

    def _on_tree_expanded(self, node: QTreeWidgetItem):
        entry = self._lazy.pop(id(node), None)
        if entry is None:
            return
        _n, q, objs = entry
        node.takeChildren()
        tv = self.report_tree
        if q.filters:
            fnode = QTreeWidgetItem(
                node, [f"{t('tree.filters')} ({len(q.filters)})", ""])
            tv.mark_tone(fnode, "muted")
            for f in q.filters:
                QTreeWidgetItem(fnode, [str(f), t("tree.filter_cond")])
        for o in objs:
            detail = o.data_type + (f" / {o.aggregation}" if o.aggregation else "")
            if o.description:
                detail += "  —  " + o.description
            leaf = QTreeWidgetItem(node, [o.name, detail])
            if o.qualification == MEASURE:
                tv.mark_tone(leaf, "measure")

    # ----------------------------------------------------- universe özeti
    def _fill_universe_tree(self):
        tv = self.uni_tree
        tv.clear()
        uni_map: dict[str, dict[str, int]] = {}
        for r, qs in self.filtered_structure():
            for q, objs in qs:
                u = q.universe or "—"
                uni_map.setdefault(u, {}).setdefault(r.name, 0)
                uni_map[u][r.name] += len(objs)
        for u, reps in uni_map.items():
            total = sum(reps.values())
            node = QTreeWidgetItem(tv, [u, f"{total} {t('tree.usage_count')}"])
            tv.mark_group(node)
            node.setExpanded(True)
            for rep, cnt in reps.items():
                QTreeWidgetItem(node, [rep, f"{cnt} {t('tree.objects_count')}"])

        defs = getattr(self.result, "universe_defs", None) or []
        if defs:
            root = QTreeWidgetItem(
                tv, [f"{t('uni.inventory')} ({len(defs)})",
                     t("uni.encrypted_note")])
            tv.mark_group(root)
            for u in sorted(defs, key=lambda x: x.name.lower()):
                node = QTreeWidgetItem(
                    root, [u.name, ", ".join(u.connections) or "—"])
                if u.folder:
                    QTreeWidgetItem(node, [u.folder, ""])
                if u.data_foundation:
                    QTreeWidgetItem(
                        node, [t("uni.data_foundation") + ": "
                               + u.data_foundation, ""])
        conns = getattr(self.result, "connections", None) or []
        if conns:
            cnode = QTreeWidgetItem(
                tv, [f"{t('uni.connections')} ({len(conns)})", ""])
            tv.mark_group(cnode)
            for c in conns:
                QTreeWidgetItem(cnode, [str(c), ""])

    # ------------------------------------------------------------ görünüm
    def restyle(self):
        super().restyle()
        self.table.refresh_metrics()
        for b in self.badges.values():
            b.restyle()
        self.filter_badge.restyle()
