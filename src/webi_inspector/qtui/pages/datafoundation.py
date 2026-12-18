"""Veri temeli sayfası — Information Design Tool'un düzenine sadık.

IDT FARKI: Şema Diyagramı sayfası join grafiğinden **kendi yerleşimini
üretir** (yıldız düzeni). Burası ise `.unx` içinde saklı **gerçek IDT
konumlarını** kullanır: `TableView.getX()/getY()/getWidth()`. Yani tabloları
IDT'de nereye bıraktıysanız burada da orada duruyor.

GÖRÜNÜMLER: bir data foundation'da bir **Master View** ve istenirse
adlandırılmış görünümler bulunur; her görünüm tabloların bir alt kümesini
kendi yerleşimiyle taşır. Sekmeler bunu birebir yansıtır.

BAĞLANTI ÇİZGİLERİ: IDT gibi **kutu kenarından kutu kenarına** çizilir —
merkezden merkeze değil. Uçlara kardinalite işareti konur: `1` tarafına kısa
çizgi, `N` tarafına kargaayağı.

OTOMATİK DÜZENLE burada sıfırdan yerleşim KURMAZ: IDT düzenini korur, yalnız
üst üste binen kutuları iterek ayırır. Data foundation'ın tanıdık görüntüsü
bozulmasın diye.
"""

from __future__ import annotations

import os
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QMessageBox, QPushButton, QSizePolicy, QSplitter,
    QTabBar, QWidget,
)

from .. import diagram as D
from .. import tokens as T
from .. import widgets as W
from ..style import ui_font
from ...ui import i18n
from ...ui.i18n import t

#: Kolon gösterim kipleri — Tk sürümüyle aynı adlar
MODE_ALL, MODE_KEYS, MODE_NONE = "all", "keys", "none"

i18n.register({
    "diag.df_sub": {
        "tr": "Tablolar `.unx` içindeki gerçek IDT konumlarında. Otomatik "
              "Düzenle yalnız üst üste binenleri ayırır, düzeni bozmaz.",
        "en": "Tables sit at their real IDT positions from the .unx. Auto "
              "Arrange only separates overlaps, it does not re-lay out."},
    "diag.df_mermaid": {
        "tr": "Seçili görünümü Mermaid olarak, ya da universe+şemayı .wiuni "
              "olarak dışa aktar",
        "en": "Export the selected view as Mermaid, or the universe+schema "
              "as .wiuni"},
    "diag.view_tabs": {"tr": "Data foundation görünümleri",
                       "en": "Data foundation views"},
})


class DataFoundationPage(W.Page):
    """Bir data foundation görünümünü IDT konumlarıyla çizer."""

    def __init__(self, *, on_status: Callable[[str], None] | None = None,
                 on_export_universes: Callable[[str], None] | None = None,
                 on_import_universes: Callable[[], bool] | None = None,
                 parent=None):
        super().__init__(t("tab.df").strip(), t("diag.df_sub"),
                         parent=parent, scroll=True)
        self.result = None
        self._on_status = on_status or (lambda _s: None)
        self._on_export_universes = on_export_universes
        self._on_import_universes = on_import_universes

        self._metrics = D.foundation_metrics()
        self._col_mode = MODE_ALL
        self._tables: dict = {}          # ad -> TableInfo
        self._joins: list = []
        self._pos: dict[str, tuple[float, float]] = {}    # o anki konum
        self._base: dict[str, tuple[float, float]] = {}   # IDT / son bırakılan yer
        self._wid: dict[str, float] = {}                  # IDT genişliği
        self._scale_at_load = T.scale()   # konumlar hangi ölçekle okundu

        self._build_toolbar()
        self._build_canvas()
        self.strip = D.StatStrip(self)
        self.add(self.strip)
        self._build_commands()
        self.refresh()

    # ------------------------------------------------------------ kurulum
    def _build_toolbar(self) -> None:
        card = W.Card(pad=T.SP.md, parent=self)

        ust = W.hbox(gap=T.SP.sm)
        ust.addWidget(W.label(t("schema.universe"), "label"))
        self.uni_box = QComboBox(card)
        self.uni_box.setMinimumWidth(T.px(240))
        self.uni_box.activated.connect(lambda _i: self._universe_changed())
        ust.addWidget(self.uni_box, 1)
        card.add_layout(ust)

        alt = W.hbox(gap=T.SP.sm)
        alt.addWidget(W.label(t("df.columns"), "label"))
        # Kolon kipi bir SEKME değil bir AYAR: bölümlü denetim tam bunun için.
        self.col_seg = W.Segmented(
            [(MODE_ALL, t("df.cols_all")), (MODE_KEYS, t("df.cols_keys")),
             (MODE_NONE, t("df.cols_none"))], MODE_ALL, card)
        self.col_seg.changed.connect(self.set_column_mode)
        # Bölümlü denetim genişliğini NORMAL yazıyla ölçüyor, ama seçili
        # bölüm YARI KALIN yazıyor; "Yalnız anahtarlar" seçilince son harf
        # kırpılıyordu. Her bölüme kalın ölçüsüyle en az genişlik veriyoruz.
        self._fit_segments()
        alt.addWidget(self.col_seg)
        alt.addStretch(1)
        alt.addWidget(W.button(D.strip_glyph(t("schema.autosort")), "",
                               "shuffle", self.arrange))
        card.add_layout(alt)
        self.add(card)

    def _fit_segments(self) -> None:
        """Bölümlü denetimin her bölümüne KALIN yazı ölçüsüyle en az genişlik.

        Denetim kendi genişliğini normal yazıyla hesaplıyor ama seçili bölüm
        yarı kalın yazıyor; "Yalnız anahtarlar" seçilince son harf kırpılıyordu.
        Ölçek değişince yeniden hesaplanmalı, o yüzden ayrı yöntem.
        """
        fm = QFontMetrics(ui_font("body_em"))
        for b in self.col_seg.findChildren(QPushButton):
            b.setMinimumWidth(fm.horizontalAdvance(b.text()) + T.px(2 * T.SP.md))

    def _build_canvas(self) -> None:
        self.view = D.DiagramView(min_zoom=0.25, max_zoom=3.0,
                                  empty_text=t("df.empty"), parent=self)
        self.view.selected.connect(self._select)
        self.view.moved.connect(self._node_moved)
        self.detail = D.TableDetail(self)

        # Görünüm sekmeleri: yalnız etiket taşırlar (IDT'deki gibi), o yüzden
        # QTabWidget değil çıplak QTabBar — boş sayfa yuvası yer yemesin.
        self.tabs = QTabBar(self)
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setElideMode(Qt.ElideRight)
        self.tabs.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.tabs.setToolTip(t("diag.view_tabs"))
        self.tabs.currentChanged.connect(lambda _i: self._view_changed())

        ust = W.hbox(gap=T.SP.sm)
        # Esneme payı ARADA durur: sekmeler solda kendi boylarınca, şerit
        # sağda sabit. Sekme şeridine esneme verilirse gizliyken bile payını
        # alıyor ve yakınlaştırma düğmeleri ortaya kayıyordu.
        ust.addWidget(self.tabs, 0)
        ust.addStretch(1)
        self.zoom_bar = D.ZoomBar(self.view, self)
        ust.addWidget(self.zoom_bar, 0)

        sol = QWidget(self)
        sl = W.vbox(sol, gap=T.SP.xs)
        sl.addLayout(ust)
        sl.addWidget(self.view, 1)
        sl.addWidget(W.label(t("diag.hint"), "faint", wrap=True))

        self.split = QSplitter(Qt.Horizontal, self)
        self.split.setChildrenCollapsible(False)
        self.split.addWidget(sol)
        self.split.addWidget(self.detail)
        self.split.setStretchFactor(0, 4)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([T.px(820), T.px(300)])
        # Sayfa kaydırılabilir olduğu için tuvale en az yükseklik şart;
        # yoksa kısa pencerede diyagram birkaç piksele eziliyor.
        self.split.setMinimumHeight(T.px(360))
        self.add(self.split)
        self.body.setStretchFactor(self.split, 1)

    def _build_commands(self) -> None:
        self.add_command(W.button(t("df2.export"), "", "export",
                                  self.export, tip=t("diag.df_mermaid")))
        self.add_command(W.button(t("diag.image"), "", "download",
                                  self.export_image,
                                  tip=t("diag.image_hint")))
        self.command_stretch()
        if self._on_import_universes is not None:
            self.add_command(W.button(t("uni2.import_btn"), "",
                                      "upload", self.import_universes,
                                      tip=t("uni.import")))

    # --------------------------------------------------------------- veri
    def set_result(self, result) -> None:
        self.result = result
        self.refresh()

    def universes(self) -> list:
        """IDT konumu taşıyan (yani görünümü olan) universe'ler."""
        return [u for u in (getattr(self.result, "universe_defs", None) or [])
                if u.has_views]

    def current_universe(self):
        ad = self.uni_box.currentText()
        return next((u for u in self.universes() if u.name == ad), None)

    def current_view(self) -> dict | None:
        uni = self.current_universe()
        if uni is None or not uni.views:
            return None
        i = self.tabs.currentIndex()
        return uni.views[i] if 0 <= i < len(uni.views) else uni.views[0]

    def refresh(self) -> None:
        """Universe listesini tazeler; sayfa açılınca ve analiz sonrası çağrılır."""
        adlar = [u.name for u in self.universes()]
        onceki = self.uni_box.currentText()
        self.uni_box.blockSignals(True)
        self.uni_box.clear()
        self.uni_box.addItems(adlar)
        if adlar:
            self.uni_box.setCurrentIndex(
                adlar.index(onceki) if onceki in adlar else 0)
        self.uni_box.blockSignals(False)
        self.uni_box.setEnabled(bool(adlar))
        self._universe_changed()

    def _universe_changed(self) -> None:
        """Universe değişince görünüm sekmelerini yeniden kurar."""
        uni = self.current_universe()
        self.view.select("")
        self.tabs.blockSignals(True)
        while self.tabs.count():
            self.tabs.removeTab(0)
        goruntuler = (uni.views or []) if uni else []
        for v in goruntuler:
            self.tabs.addTab(self._view_label(v))
        if goruntuler:
            self.tabs.setCurrentIndex(0)
        self.tabs.blockSignals(False)
        # Tek görünüm olsa bile sekme durur: adını ve tablo sayısını söyler
        # (IDT'de de Master View sekmesi tek başına görünür).
        self.tabs.setVisible(bool(goruntuler))
        self._view_changed()

    @staticmethod
    def _view_label(v: dict) -> str:
        """Sekme etiketi: görünüm adı + tablo sayısı (Tk ile birebir)."""
        ad = v.get("name") or t("df.master")
        if v.get("master"):
            ad = t("df.master") + (f' ({v["name"]})' if v.get("name")
                                   and v["name"] != "Master" else "")
        return f'  {ad}  ({len(v.get("tables") or [])})  '

    def _view_changed(self) -> None:
        self._load_view()
        self._relayout()
        self.view.zoom_fit()
        self._select("")
        self._summary()

    # -------------------------------------------------------------- çizim
    def _load_view(self) -> None:
        """Görünümdeki tabloları ve IDT konumlarını okur."""
        self._tables, self._joins = {}, []
        self._pos, self._base, self._wid = {}, {}, {}
        self._scale_at_load = T.scale()
        uni, view = self.current_universe(), self.current_view()
        if uni is None or not view:
            return
        tumu = {ti.get("name", ""): ti for ti in (uni.table_infos or [])}
        for tv in view.get("tables") or []:
            ad = tv.get("name", "")
            if not ad:
                continue
            # Görünümde olup tanımı gelmemiş tablo olabilir; boş kabukla göster
            self._tables[ad] = tumu.get(ad, {"name": ad, "columns": []})
            # IDT konumu arayüz ölçeğiyle birlikte ölçeklenir; yoksa ölçek
            # 1.60'ta kutular büyür, konumlar yerinde kalıp binerdi.
            self._pos[ad] = D.scale_point(float(tv.get("x", 0) or 0),
                                          float(tv.get("y", 0) or 0))
            self._base[ad] = self._pos[ad]
            self._wid[ad] = max(self._metrics.width,
                                float(tv.get("w", 0) or 0) * T.scale())
        # Yalnız bu görünümdeki tablolar arasındaki join'ler
        self._joins = [j for j in (uni.joins or [])
                       if j.get("left") in self._pos and j.get("right") in self._pos]

    def _visible_columns(self, ti: dict) -> list:
        """Kip'e göre gösterilecek kolonlar."""
        cols = ti.get("columns") or []
        if self._col_mode == MODE_NONE:
            return []
        if self._col_mode == MODE_KEYS:
            # PK tanımlı değilse ad kalıbından TAHMİN ETME — yanıltıcı olur;
            # boş dönmek "bu tabloda PK yok" bilgisini dürüstçe gösterir.
            return [c for c in cols if c.get("primaryKey")]
        return cols

    def _node_specs(self) -> list[D.NodeSpec]:
        m = self._metrics
        out: list[D.NodeSpec] = []
        for ad, ti in self._tables.items():
            kip = self._visible_columns(ti)
            gosterilen = kip[:m.max_cols]
            out.append(D.NodeSpec(
                name=ad,
                kind=(ti.get("kind") or "database"),
                x=self._pos.get(ad, (0.0, 0.0))[0],
                y=self._pos.get(ad, (0.0, 0.0))[1],
                width=self._wid.get(ad, m.width),
                columns=[D.ColumnRow(
                    name=str(c.get("name", "")),
                    data_type=str(c.get("dataType", "") or ""),
                    primary_key=bool(c.get("primaryKey")),
                    visible=bool(c.get("visible", True)),
                    nullable=bool(c.get("nullable", True)),
                    calculated=bool(c.get("calculated")),
                ) for c in gosterilen],
                # Yalnız MAX_COLS sınırına takılanlar sayılır; kip gereği
                # gizlenenler "eksik" değildir.
                hidden_count=max(0, len(kip) - len(gosterilen)),
                tooltip=self._table_tip(ad, ti),
            ))
        return out

    def _rebuild(self) -> None:
        specs = self._node_specs()
        uni = self.current_universe()
        self.view.set_empty_text(self._empty_text(uni))
        self.view.set_model(D.DiagramModel(
            nodes=specs,
            edges=[D.EdgeSpec(left=j["left"], right=j["right"],
                              cardinality=j.get("cardinality", ""),
                              outer=(j["outerType"] if D.is_outer(j) else ""),
                              shortcut=bool(j.get("shortcut")),
                              tooltip=self._join_tip(j))
                   for j in self._joins],
            metrics=self._metrics, variant="foundation"))

    def _relayout(self) -> None:
        """Taban konumlara dön, sonra yalnız üst üste binenleri ayır.

        Kolon kipi kutu YÜKSEKLİĞİNİ değiştirir: "tüm kolonlar"a geçince
        kutular uzayıp alttakinin üstüne binebilir. Bu yüzden önce taban (IDT
        ya da sürüklenmiş) konumlara dönülür, sonra binme varsa çözülür.
        """
        for ad, xy in self._base.items():
            if ad in self._pos:
                self._pos[ad] = xy
        self._arrange(only_if_overlapping=True)

    def _arrange(self, only_if_overlapping: bool = False) -> None:
        if not self._pos:
            self._rebuild()
            return
        specs = {s.name: s for s in self._node_specs()}
        boyut = {n: D.node_size(s, self._metrics) for n, s in specs.items()}
        if only_if_overlapping and not D.overlapping(self._pos, boyut):
            # IDT konumları çoğu zaman düzgündür; binmiyorsa HİÇ DOKUNULMAZ.
            self._rebuild()
            return
        D.resolve_overlaps(self._pos, boyut,
                           margin=T.px(D.FOUNDATION_MARGIN))
        # Çözülen düzen artık TABANDIR; kolon kipi değişince buraya dönülür,
        # her seferinde ham IDT konumlarına geri sıçramaz.
        self._base.update(self._pos)
        self._rebuild()

    def arrange(self) -> None:
        """Kutuları üst üste binmeyecek şekilde yeniden yerleştirir.

        IDT konumlarını KORUR: sıfırdan yerleşim kurmaz, yalnız çakışanları iter.
        """
        self._arrange(only_if_overlapping=False)
        self.view.zoom_fit()

    def set_column_mode(self, mode: str) -> None:
        """Kolon kipini değiştirir ve yerleşimi tazeler (yakınlaştırma korunur)."""
        self._col_mode = mode if mode in (MODE_ALL, MODE_KEYS, MODE_NONE) \
            else MODE_ALL
        if self.col_seg.value() != self._col_mode:
            self.col_seg.set_value(self._col_mode)
        self._relayout()
        self._summary()

    def column_mode(self) -> str:
        return self._col_mode

    # --------------------------------------------------------------- özet
    def _empty_text(self, uni) -> str:
        if uni is not None:
            return t("df.empty")
        return (t("df.need_content")
                if getattr(self.result, "universe_defs", None) else t("uni.none"))

    def _summary(self) -> None:
        """N tablo · N join · N görünüm · [kartezyen] · [çoklu SQL] · [açıklama]."""
        uni, view = self.current_universe(), self.current_view()
        if uni is None:
            # Tuval zaten aynı cümleyi yazıyor; şeritte tekrarlamıyoruz.
            self.set_metric("")
            self.strip.set_items([])
            self.strip.setVisible(False)
            return
        self.strip.setVisible(True)
        st = uni.df_settings or {}
        n_tbl = len(view.get("tables") or []) if view else 0
        ogeler = [("table", f'{n_tbl} {t("unidet.tables")}'),
                  ("shuffle", f'{len(self._joins)} join'),
                  ("eye", f'{len(uni.views)} {t("df.views")}')]
        if st.get("cartesian"):
            ogeler.append(("warning", t("df.cartesian")))
        if st.get("multiSql"):
            ogeler.append(("layers", t("df.multisql")))
        if view and view.get("description"):
            ogeler.append(("note", str(view["description"])))
        self.strip.set_items(ogeler)
        self.set_metric(str(n_tbl))
        self._on_status(self.strip.text())

    def _table_tip(self, ad: str, ti: dict) -> str:
        satir = [ad]
        tur = ti.get("kind") or ""
        if tur:
            satir.append(f'{t("schema.kind")}: {tur}')
        if ti.get("aliasOf"):
            satir.append(f'{t("schema.alias_of")}: {ti["aliasOf"]}')
        pk = ti.get("primaryKey") or []
        if pk:
            satir.append(f'{t("schema.pk")}: {", ".join(pk)}')
        if ti.get("inherited"):
            satir.append(t("df.inherited"))
        satir.append(f'{len(ti.get("columns") or [])} {t("unidet.columns")}')
        if not ti.get("columns"):
            satir.append(t("df.no_def"))
        return "\n".join(satir)

    @staticmethod
    def _join_tip(j: dict) -> str:
        satir = [f'{j["left"]}  {D.cardinality_label(j.get("cardinality", ""))}'
                 f'  {j["right"]}']
        if D.is_outer(j):
            satir.append(f'{t("diag.outer")}: {j["outerType"]}')
        if j.get("shortcut"):
            satir.append(t("schema.shortcut"))
        if j.get("expression"):
            satir.append(str(j["expression"]))
        return "\n".join(satir)

    # ---------------------------------------------------------- etkileşim
    def _select(self, name: str) -> None:
        """Seçili tablonun ayrıntısını sağ panele döker (şema sayfasıyla aynı)."""
        self.detail.show_table(self.current_universe(), name)

    def _node_moved(self, name: str, x: float, y: float) -> None:
        # Elle bırakılan yer artık TABAN konumdur: kolon kipi değişince ya da
        # yeniden çizimde kullanıcının düzeni geri gelsin.
        self._pos[name] = (x, y)
        self._base[name] = (x, y)

    # ------------------------------------------------------- dışa aktarma
    def export(self, path: str = "") -> bool:
        """Data foundation'ı dosyaya yazar.

        Uzantıya göre iki biçim: `.wiuni` tüm universe + görünüm + konum
        bilgisini taşır (içe aktarılabilir), `.mmd`/`.md` ise yalnız o anki
        görünümün Mermaid ER diyagramıdır (belgeye yapıştırmak için).
        """
        uni = self.current_universe()
        if uni is None:
            QMessageBox.information(self, t("app.title"), self._empty_text(uni))
            return False
        view = self.current_view() or {}
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self, t("df.export_title"),
                f"{os.path.splitext(uni.name)[0]}_df.wiuni",
                f'{t("uni.file_type")} (*.wiuni);;Mermaid (*.mmd);;'
                f'Markdown (*.md);;{t("dlg.all_files")} (*.*)')
        if not path:
            return False
        if not path.lower().endswith((".mmd", ".md")):
            if self._on_export_universes is None:
                QMessageBox.information(self, t("app.title"), t("uni.none"))
                return False
            self._on_export_universes(path)
            return True
        try:
            adlar = {tv.get("name", "") for tv in (view.get("tables") or [])}
            metin = D.to_mermaid(uni, "", only=adlar)
            if path.lower().endswith(".md"):
                metin = "```mermaid\n" + metin + "\n```\n"
            with open(path, "w", encoding="utf-8") as f:
                f.write(metin)
        except Exception as exc:                       # noqa: BLE001
            QMessageBox.critical(self, t("app.title"),
                                 f'{t("dlg.csv_error")}\n{exc}')
            return False
        self._saved(path)
        return True

    def export_image(self, path: str = "") -> bool:
        """Görünümü PNG ya da SVG olarak yazar."""
        if not self.view.node_names():
            QMessageBox.information(self, t("app.title"),
                                    self._empty_text(self.current_universe()))
            return False
        uni = self.current_universe()
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self, t("diag.image_title"),
                f"{os.path.splitext(uni.name)[0] if uni else 'df'}_df.png",
                f'{t("diag.image_png")} (*.png);;{t("diag.image_svg")} (*.svg)')
        if not path:
            return False
        try:
            self.view.export_image(path)
        except Exception as exc:                       # noqa: BLE001
            QMessageBox.critical(self, t("app.title"),
                                 f'{t("diag.save_error")}\n{exc}')
            return False
        self._saved(path, t("diag.saved"))
        return True

    def import_universes(self) -> bool:
        """`.wiuni` dosyasını yükletir ve bu sayfayı tazeler."""
        if self._on_import_universes is None:
            return False
        ok = bool(self._on_import_universes())
        if ok:
            self.refresh()
        return ok

    def _saved(self, path: str, prefix: str = "") -> None:
        msg = f'{prefix or t("dlg.csv_saved")} {path}'
        self._on_status(msg)
        W.Toast(self.window(), os.path.basename(path), "ok")

    # ------------------------------------------------------------ görünüm
    def restyle(self) -> None:
        super().restyle()
        self._metrics = D.foundation_metrics()
        self._fit_segments()
        self.view.restyle()
        self.detail.restyle()
        self.strip.restyle()
        # Ölçek değiştiyse IDT konumları/genişlikleri yeni çarpanla yeniden
        # okunmalı; yalnız tema değiştiyse kullanıcının sürüklemeleri kalsın.
        if abs(T.scale() - self._scale_at_load) > 1e-6:
            self._load_view()
        self._relayout()
