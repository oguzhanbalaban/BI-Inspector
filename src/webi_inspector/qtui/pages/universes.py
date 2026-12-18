"""Universe'ler sayfası — solda liste, sağda ayrıntı.

Düzen WebI'nin kendi mantığıyla aynı: bölmeler sürüklenerek genişletilir,
her bölümün kendi araması vardır. Liste SOLDA durur ki nesne ağacı sayfanın
tüm yüksekliğini kullanabilsin — nesne listesi dar bir şeride sıkışırsa
hiçbir işe yaramıyor.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QLineEdit, QSizePolicy, QSplitter, QTabWidget, QTreeWidgetItem,
    QWidget,
)

from .. import tokens as T
from .. import widgets as W
from ..table import Column, DataTable
from ..trees import BaseTree
from ...ui.i18n import t

UNI_COLUMNS = [
    ("name", "unicol.name", 210, False),
    ("folder", "unicol.folder", 220, True),
    ("connections", "unicol.connections", 130, False),
    ("data_foundation", "unicol.df", 170, False),
    ("owner", "unicol.owner", 110, False),
    ("updated", "unicol.updated", 110, False),
    ("size", "unicol.size", 90, False),
    ("cuid", "unicol.cuid", 190, False),
]


def _flags(o: dict) -> str:
    """Nesnenin IDT'de VARSAYILANDAN SAPAN ayarlarını kısa rozetlere çevirir.

    Yalnız sapmalar yazılır; her satıra aynı metni basmak göze hiçbir şey
    seçtirmez.
    """
    f = []
    durum = (o.get("state") or "").upper()
    if durum and durum not in ("ACTIVE", "ACTIVE_STATE"):
        f.append(durum.title())
    erisim = (o.get("accessLevel") or "").upper()
    if erisim and erisim not in ("PUBLIC", "PUBLIC_LEVEL"):
        f.append(erisim.title())
    if o.get("inResults") is False:
        f.append("⊘" + t("unidet.f_result"))
    if o.get("inConditions") is False:
        f.append("⊘" + t("unidet.f_cond"))
    if o.get("inSort") is False:
        f.append("⊘" + t("unidet.f_sort"))
    if o.get("lov"):
        f.append("☰ " + str(o["lov"])[:14])
    if o.get("geo"):
        f.append("geo")
    if o.get("highPrecision"):
        f.append("high precision")
    if o.get("mandatory"):
        f.append("❗" + t("unidet.f_mandatory"))
    if o.get("onUniverse"):
        f.append(t("unidet.f_on_universe"))
    if o.get("onLov"):
        f.append(t("unidet.f_on_lov"))
    return "  ".join(f)


class UniversesPage(W.Page):
    """Universe envanteri ve seçili universe'ün içeriği."""

    def __init__(self, *, on_status: Callable[[str], None] | None = None,
                 on_read_content: Callable[[], None] | None = None,
                 on_export_wiuni: Callable[[], None] | None = None,
                 on_import_wiuni: Callable[[], None] | None = None,
                 on_export_csv: Callable[[], None] | None = None,
                 parent=None):
        super().__init__(t("page.universes"), parent=parent, scroll=False)
        self.result = None
        self._on_status = on_status or (lambda _s: None)

        self.add_header_action(
            W.button(t("uni.read_content"), "primary", "database",
                     on_read_content or (lambda: None)))
        self.add_header_action(
            W.button(t("uni2.export_btn"), "", "export",
                     on_export_wiuni or (lambda: None),
                     tip=t("uni.export_all")))
        self.add_header_action(
            W.button(t("uni2.import_btn"), "", "upload",
                     on_import_wiuni or (lambda: None)))
        self.add_header_action(
            W.button(t("uni.export"), "ghost", "",
                     on_export_csv or (lambda: None)))
        self.btn_list = W.icon_button("caret_left", t("uni.hide_list"),
                                      self._toggle_list, checkable=True)
        self.add_header_action(self.btn_list)

        self.split = QSplitter(Qt.Horizontal, self)
        self.split.setChildrenCollapsible(False)
        self.add(self.split)
        self.body.setStretchFactor(self.split, 1)

        self._build_list()
        self._build_detail()
        self.split.setSizes([T.px(290), T.px(900)])

    # --------------------------------------------------------------- liste
    def _build_list(self):
        box = QWidget(self.split)
        lay = W.vbox(box, gap=T.SP.sm, margins=(0, 0, T.SP.sm, 0))
        lay.addWidget(W.label(t("uni.list_title"), "label"))
        self.search = QLineEdit(box)
        self.search.setPlaceholderText(t("uni.search_ph"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _s: self._fill_list())
        lay.addWidget(self.search)
        self.nav = BaseTree([t("unicol.name"), t("uni.objcount")], [190, 60], box)
        self.nav.setRootIsDecorated(False)
        self.nav.currentItemChanged.connect(lambda *_a: self._show_selected())
        lay.addWidget(self.nav, 1)
        self.list_box = box
        self.split.addWidget(box)

    def _toggle_list(self):
        hidden = self.btn_list.isChecked()
        self.list_box.setVisible(not hidden)
        self.btn_list.setToolTip(
            t("uni.show_list") if hidden else t("uni.hide_list"))

    # -------------------------------------------------------------- ayrıntı
    def _build_detail(self):
        box = QWidget(self.split)
        lay = W.vbox(box, gap=T.SP.sm)

        self.det_head = QWidget(box)
        head = W.hbox(self.det_head, gap=T.SP.md)
        self.det_title = W.label(t("unidet.pick"), "title")
        head.addWidget(self.det_title)
        self.det_count = W.label("", "faint")
        head.addWidget(self.det_count, 1)
        lay.addWidget(self.det_head)

        self.tabs = QTabWidget(box)
        self.tabs.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        # --- bilgi --------------------------------------------------------
        self.info = W.KeyValueView(t("unidet.col_field"), t("unidet.col_value"))
        self.tabs.addTab(self.info, t("unidet.tab_info"))

        # --- nesneler ------------------------------------------------------
        objs = QWidget(box)
        ol = W.vbox(objs, gap=T.SP.sm,
                    margins=(T.SP.sm, T.SP.sm, T.SP.sm, T.SP.sm))
        obar = W.hbox(gap=T.SP.sm)
        self.obj_search = QLineEdit(objs)
        self.obj_search.setPlaceholderText(t("unidet.find"))
        self.obj_search.setClearButtonEnabled(True)
        self.obj_search.textChanged.connect(lambda _s: self._show_selected(True))
        obar.addWidget(self.obj_search, 1)
        self.kind_box = QComboBox(objs)
        self.kind_box.addItems([t("common.all"), "Dimension", "Measure",
                                "Attribute", "Filter"])
        self.kind_box.currentIndexChanged.connect(
            lambda _i: self._show_selected(True))
        obar.addWidget(self.kind_box)
        obar.addWidget(W.button(t("tree.expand_all"), "ghost", "plus",
                                lambda: self.obj_tree.expandAll()))
        obar.addWidget(W.button(t("tree.collapse_all"), "ghost", "minus",
                                lambda: self.obj_tree.collapseAll()))
        ol.addLayout(obar)
        self.obj_tree = BaseTree(
            [t("unidet.col_object"), t("unidet.col_kind"),
             t("unidet.col_dtype"), t("unidet.col_aggr"),
             t("unidet.col_flags"), t("unidet.col_sql")],
            [260, 90, 85, 85, 140, 320], objs)
        ol.addWidget(self.obj_tree, 1)
        self.tabs.addTab(objs, t("unidet.tab_objects"))

        # --- tablolar -------------------------------------------------------
        self.tbl_tree = BaseTree([t("unidet.col_table"), t("unidet.col_dtype")],
                                 [400, 140], box)
        self.tabs.addTab(self.tbl_tree, t("unidet.tab_tables"))

        # --- liste ----------------------------------------------------------
        self.table = DataTable([
            Column(key, t(tkey), w, stretch=st,
                   align="right" if key == "size" else "left",
                   mono=(key == "cuid"),
                   getter=self._cell_getter(key))
            for key, tkey, w, st in UNI_COLUMNS])
        self.table.selection_changed.connect(self._row_picked)
        self.tabs.addTab(self.table, t("unidet.tab_list"))

        lay.addWidget(self.tabs, 1)
        self.empty = W.EmptyState("layers", t("empty.universe.title"),
                                  t("empty.universe.body"))
        lay.addWidget(self.empty)
        self.detail_box = box
        self.split.addWidget(box)

    @staticmethod
    def _cell_getter(key: str):
        def get(u):
            if key == "connections":
                return ", ".join(u.connections) or "—"
            if key == "size":
                return u.size
            if key == "updated":
                return (u.updated or "")[:10] or "—"
            return getattr(u, key, "") or "—"
        return get

    # ------------------------------------------------------------------ veri
    def set_result(self, result):
        self.result = result
        self.refresh()

    def refresh(self):
        defs = list(getattr(self.result, "universe_defs", []) or [])
        has = bool(defs)
        self.tabs.setVisible(has)
        self.empty.setVisible(not has)
        # Arşivde hiç universe yoksa TEK bir mesaj kalsın: "bir universe
        # seçin" başlığı ile "universe tanımı yok" boş durumu aynı anda
        # ekrandaydı ve ikisi birbiriyle çelişiyordu.
        self.det_head.setVisible(has)
        self.list_box.setVisible(has and not self.btn_list.isChecked())
        self.btn_list.setEnabled(has)
        self.table.set_rows(defs)
        self._fill_list()
        self._show_selected()
        n_content = sum(1 for u in defs if u.has_content)
        self.set_metric(str(len(defs)))
        conns = list(getattr(self.result, "connections", []) or [])
        parts = []
        if defs:
            parts.append(f"{n_content}/{len(defs)} {t('uni.content_read')}")
        if conns:
            parts.append(f"{len(conns)} {t('uni.conn_count')}: " + ", ".join(conns))
        self.set_subtitle("   ·   ".join(parts))

    def _term(self) -> str:
        return (self.search.text() or "").strip().lower()

    def _fill_list(self):
        keep = self.selected_universe()
        self.nav.blockSignals(True)
        self.nav.clear()
        term = self._term()
        pick = None
        for u in list(getattr(self.result, "universe_defs", []) or []):
            if term and term not in u.name.lower() \
                    and term not in (u.folder or "").lower():
                continue
            n = len(u.objects)
            node = QTreeWidgetItem(self.nav, [u.name, str(n) if n else "—"])
            node.setData(0, Qt.UserRole + 1, u.cuid or u.name)
            node.setToolTip(0, u.folder or u.name)
            if u.has_content:
                self.nav.mark_tone(node, "accent")
            if keep is not None and (u.cuid or u.name) == (keep.cuid or keep.name):
                pick = node
        self.nav.blockSignals(False)
        if pick is not None:
            self.nav.setCurrentItem(pick)
        elif self.nav.topLevelItemCount():
            self.nav.setCurrentItem(self.nav.topLevelItem(0))

    def selected_universe(self):
        node = self.nav.currentItem()
        key = node.data(0, Qt.UserRole + 1) if node is not None else ""
        for u in getattr(self.result, "universe_defs", []) or []:
            if (u.cuid or u.name) == key:
                return u
        return None

    def _row_picked(self, row):
        if row is None:
            return
        key = row.cuid or row.name
        for i in range(self.nav.topLevelItemCount()):
            node = self.nav.topLevelItem(i)
            if node.data(0, Qt.UserRole + 1) == key:
                self.nav.setCurrentItem(node)
                return

    # ---------------------------------------------------------- ayrıntı doldur
    def _show_selected(self, keep_tab: bool = False):
        uni = self.selected_universe()
        self.obj_tree.clear()
        self.tbl_tree.clear()
        self.info.clear()
        if uni is None:
            self.det_title.setText(t("unidet.pick"))
            self.det_count.setText("")
            return
        self.det_title.setText(uni.name)
        self._fill_info(uni)

        if not uni.has_content:
            reason = uni.content_error or t("unidet.locked")
            QTreeWidgetItem(self.obj_tree, [reason])
            QTreeWidgetItem(self.tbl_tree, [reason])
            self.det_count.setText(t("unidet.no_content"))
            return

        term = (self.obj_search.text() or "").strip().lower()
        want = self.kind_box.currentText()
        if want == t("common.all"):
            want = "all"

        nodes: dict[str, QTreeWidgetItem | None] = {"": None}

        def folder_node(path: str):
            if path in nodes:
                return nodes[path]
            parent, _, leaf = path.rpartition("/")
            node = QTreeWidgetItem(folder_node(parent) or self.obj_tree, [leaf])
            self.obj_tree.mark_group(node)
            node.setExpanded(True)
            nodes[path] = node
            return node

        counts: dict[str, int] = {}
        shown = 0
        for o in uni.objects:
            kind = o.get("kind", "") or "?"
            counts[kind] = counts.get(kind, 0) + 1
            if want != "all" and kind != want:
                continue
            name = o.get("name") or ""
            sql = " ".join((o.get("select") or "").split())
            where = " ".join((o.get("where") or "").split())
            if where:
                sql = (sql + "   [WHERE] " + where) if sql else "[WHERE] " + where
            if term and term not in name.lower() and term not in sql.lower():
                continue
            node = QTreeWidgetItem(
                folder_node(o.get("folder", "") or "") or self.obj_tree,
                [name, kind, o.get("dataType", "") or "",
                 o.get("projection", "") or "", _flags(o), sql])
            if kind == "Measure":
                self.obj_tree.mark_tone(node, "measure")
            node.setToolTip(5, sql)
            if o.get("description"):
                desc = QTreeWidgetItem(node, [o["description"][:200], "", "",
                                              "", "", ""])
                self.obj_tree.mark_tone(desc, "muted")
            shown += 1

        n_col = 0
        for tbl, cols in (uni.tables or {}).items():
            hit = [c for c in cols
                   if not term or term in str(c).lower() or term in tbl.lower()]
            n_col += len(cols)
            if term and not hit:
                continue
            node = QTreeWidgetItem(self.tbl_tree, [f"{tbl}  ({len(cols)})", ""])
            self.tbl_tree.mark_group(node)
            for c in hit:
                cname, _, dtype = str(c).partition(":")
                QTreeWidgetItem(node, [cname, dtype])

        parts = [f"{cnt} {kind}" for kind, cnt in sorted(counts.items())]
        parts.append(f"{len(uni.tables or {})} {t('unidet.tables')}")
        parts.append(f"{n_col} {t('unidet.columns')}")
        if term or want != "all":
            parts.append(f"→ {shown} {t('unidet.matched')}")
        if getattr(uni, "content_source", "") == "cms":
            parts.append(t("unidet.from_cms"))
        self.det_count.setText("   ·   ".join(parts))
        if not keep_tab and self.tabs.currentIndex() == 0 and uni.objects:
            pass        # kullanıcının sekmesini değiştirme

    def _fill_info(self, uni):
        inf = self.info
        for key, value in ((t("unicol.name"), uni.name),
                           (t("unicol.folder"), uni.folder),
                           (t("unicol.connections"), ", ".join(uni.connections)),
                           (t("unicol.df"), uni.data_foundation),
                           (t("unicol.owner"), uni.owner),
                           (t("unicol.updated"), uni.updated),
                           (t("unicol.size"), f"{uni.size:,} B"),
                           (t("unicol.desc"), uni.description)):
            inf.pair(key, value)
        inf.pair(t("unicol.cuid"), uni.cuid, mono=True)
        inf.pair(t("unidet.status"),
                 t("unidet.status_read") if uni.has_content
                 else (uni.content_error or t("unidet.status_locked")))

        st = uni.settings or {}
        if st:
            g = inf.group(t("unidet.grp_settings"))
            if st.get("description"):
                inf.pair(t("unicol.desc"), st["description"], g)
            satir = (f'{t("unidet.set_rows_limited")}  ({st.get("sizeLimit", 0):,})'
                     if st.get("sizeLimited") else t("unidet.set_unlimited"))
            inf.pair(t("unidet.set_rows"), satir, g)
            sure = (f'{st.get("timeLimit", 0)} sn' if st.get("timeLimited")
                    else t("unidet.set_unlimited"))
            inf.pair(t("unidet.set_time"), sure, g)
            evet, hayir = t("common.yes"), t("common.no")
            inf.pair(t("unidet.set_subq"),
                     evet if st.get("subqueries") else hayir, g)
            inf.pair(t("unidet.set_combq"),
                     evet if st.get("combinedQueries") else hayir, g)
            if st.get("views"):
                inf.pair(t("unidet.set_views"), ", ".join(st["views"]), g)

        if uni.parameters:
            g = inf.group(f'{t("unidet.grp_params")}  ({len(uni.parameters)})')
            for p in uni.parameters:
                bits = []
                if p.get("prompted"):
                    bits.append(p.get("promptText") or t("unidet.prompted"))
                if p.get("dataType"):
                    bits.append(str(p["dataType"]))
                if p.get("multiValue"):
                    bits.append(t("unidet.multi"))
                if p.get("listOnly"):
                    bits.append(t("unidet.list_only"))
                if p.get("hidden"):
                    bits.append(t("schema.hidden"))
                inf.pair(p.get("name", ""), "  ·  ".join(bits), g)

        if uni.lovs:
            g = inf.group(f'{t("unidet.grp_lovs")}  ({len(uni.lovs)})', False)
            for l in uni.lovs:
                bits = [l.get("kind", "")]
                if l.get("hidden"):
                    bits.append(t("schema.hidden"))
                inf.pair(l.get("name", ""),
                         "  ·  ".join(x for x in bits if x), g)

        if uni.navigation_paths:
            g = inf.group(f'{t("unidet.grp_nav")}  ({len(uni.navigation_paths)})')
            for n in uni.navigation_paths:
                inf.pair(n.get("name", ""),
                         " → ".join(n.get("dimensions") or []), g)

        if uni.aggregates:
            g = inf.group(f'{t("unidet.grp_agg")}  ({len(uni.aggregates)})', False)
            for a in uni.aggregates:
                inf.pair(a.get("table", ""),
                         ", ".join(a.get("objects") or []), g)

    # ------------------------------------------------------------ görünüm
    def on_show(self):
        self.refresh()

    def restyle(self):
        super().restyle()
        self.table.refresh_metrics()
