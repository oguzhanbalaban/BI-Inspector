"""Şema diyagramı sayfası — universe'ün yıldız yerleşimli ER görünümü.

VERİ NEREDEN GELİYOR: `UniverseReader` data foundation'dan tabloları
(`tableInfos`), join'leri (`joins`) ve context'leri (`contexts`) çıkarır.
Bunlar ancak **İçeriği Oku (CMS)** yapıldıktan sonra dolar.

YERLEŞİM iki aşamalıdır:
  1. **Yıldız yerleşimi** — join grafiği bağlı bileşenlere ayrılır; her
     bileşende en çok join'e sahip tablo merkeze, komşuları çevresine halka
     biçiminde.
  2. **Çakışma çözme** — kutular gerçek boyutlarıyla ele alınıp üst üste
     binenler itilerek ayrılır. Bu adım olmadan kolonlar açıkken kutular
     birbirinin üstüne biniyordu.

Kullanıcı bir tabloyu sürüklerse konumu ELLE SABİTLENİR; görünüm değişiminde
(kolon göster/gizle) korunur. "Otomatik Düzenle" sabitlemeleri temizleyip
1+2'yi baştan çalıştırır.

VERİ TEMELİ SAYFASINDAN FARKI: orada yerleşim `.unx` içindeki GERÇEK IDT
konumlarıdır; burada join grafiğinden ÜRETİLİR.
"""

from __future__ import annotations

import os
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QMessageBox, QSplitter, QWidget,
)

from .. import diagram as D
from .. import tokens as T
from .. import widgets as W
from ...ui import i18n
from ...ui.i18n import t

i18n.register({
    "diag.schema_sub": {
        "tr": "Join grafiğinden üretilmiş yıldız yerleşimi. Kutuları "
              "sürükleyerek düzenleyin, context seçerek tek bir yıldızı "
              "yalıtın.",
        "en": "Star layout generated from the join graph. Drag the boxes to "
              "rearrange, pick a context to isolate a single star."},
    "diag.schema_mermaid": {"tr": "Mermaid ER diyagramı olarak dışa aktar",
                            "en": "Export as a Mermaid ER diagram"},
})


class SchemaPage(W.Page):
    """Universe şema diyagramı — yıldız düzeni, PK'ler, join kardinaliteleri."""

    def __init__(self, *, on_status: Callable[[str], None] | None = None,
                 on_export_universes: Callable[[str], None] | None = None,
                 on_import_universes: Callable[[], bool] | None = None,
                 parent=None):
        super().__init__(t("menu.view.schema"), t("diag.schema_sub"),
                         parent=parent, scroll=True)
        self.result = None
        self._on_status = on_status or (lambda _s: None)
        self._on_export_universes = on_export_universes
        self._on_import_universes = on_import_universes

        self._metrics = D.schema_metrics()
        self._tables: dict = {}          # ad -> TableInfo (context süzgecinden ÖNCE)
        self._joins: list = []           # context süzgecinden SONRA
        self._pos: dict[str, tuple[float, float]] = {}
        self._manual: set[str] = set()   # kullanıcının elle taşıdıkları

        self._build_toolbar()
        self._build_canvas()
        self.strip = D.StatStrip(self)
        self.add(self.strip)
        self._build_commands()
        self.render()

    # ------------------------------------------------------------ kurulum
    def _build_toolbar(self) -> None:
        """Seçiciler üstte, görünüm denetimleri altta — iki satır.

        Hepsi tek satıra dizilince 900 piksel genişlikte yatay kaydırma
        çubuğu çıkıyordu; sayfa kaydırılabilir olduğu için bu hemen göze
        batıyor. İki satır dar ekranda da taşmıyor.
        """
        card = W.Card(pad=T.SP.md, parent=self)

        ust = W.hbox(gap=T.SP.sm)
        ust.addWidget(W.label(t("schema.universe"), "label"))
        self.uni_box = QComboBox(card)
        self.uni_box.setMinimumWidth(T.px(220))
        self.uni_box.activated.connect(lambda _i: self._universe_changed())
        ust.addWidget(self.uni_box, 3)
        ust.addSpacing(T.px(T.SP.sm))
        ust.addWidget(W.label(t("schema.context"), "label"))
        self.ctx_box = QComboBox(card)
        self.ctx_box.setMinimumWidth(T.px(150))
        self.ctx_box.activated.connect(lambda _i: self.render())
        ust.addWidget(self.ctx_box, 2)
        card.add_layout(ust)

        alt = W.hbox(gap=T.SP.sm)
        self.cols_check = QCheckBox(t("schema.show_cols"), card)
        self.cols_check.setChecked(True)
        # keep_positions=True: kolon göster/gizle bir GÖRÜNÜM değişimidir,
        # kullanıcının elle taşıdığı kutular yerinde kalmalı.
        self.cols_check.toggled.connect(lambda _b: self.render(True))
        alt.addWidget(self.cols_check)
        alt.addStretch(1)
        alt.addWidget(W.button(D.strip_glyph(t("schema.autosort")), "",
                               "shuffle", self.auto_arrange))
        card.add_layout(alt)
        self.add(card)

    def _build_canvas(self) -> None:
        self.view = D.DiagramView(min_zoom=0.3, max_zoom=2.5,
                                  empty_text=t("schema.empty"), parent=self)
        self.view.selected.connect(self._select)
        self.view.moved.connect(self._node_moved)
        self.detail = D.TableDetail(self)

        # Yakınlaştırma şeridi tuvalin hemen üstünde durur — IDT'de de öyle,
        # ve komut çubuğuna konursa "dosyaya yaz" düğmeleriyle karışıyor.
        # Kullanım ipucu tuvalin ALTINDA; Veri Temeli sayfasıyla aynı düzen.
        ust = W.hbox(gap=T.SP.sm)
        ust.addStretch(1)
        self.zoom_bar = D.ZoomBar(self.view, self)
        ust.addWidget(self.zoom_bar)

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
        # Sayfa KAYDIRILABİLİR; tuvale bir en az yükseklik verilmezse kısa
        # pencerede diyagram birkaç piksele eziliyor. Bu değerle 900x560'ta
        # bile okunur kalıyor, gerisini sayfa kaydırması hallediyor.
        self.split.setMinimumHeight(T.px(360))
        self.add(self.split)
        self.body.setStretchFactor(self.split, 1)

    def _build_commands(self) -> None:
        self.add_command(W.button(D.strip_glyph(t("schema.export")), "",
                                  "export", self.export_mermaid,
                                  tip=t("diag.schema_mermaid")))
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
        """Şeması çizilebilecek universe'ler (içeriği okunmuş olanlar)."""
        return [u for u in (getattr(self.result, "universe_defs", None) or [])
                if u.has_schema]

    def current_universe(self):
        ad = self.uni_box.currentText()
        return next((u for u in self.universes() if u.name == ad), None)

    def current_context(self) -> str:
        """Seçili context adı; "(tümü)" seçiliyse boş dizge."""
        ad = self.ctx_box.currentText()
        return "" if ad == t("schema.all_contexts") else ad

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
        self._manual.clear()
        self.render()

    def _universe_changed(self) -> None:
        self._manual.clear()
        self.view.select("")        # eski universe'ün seçimi taşınmasın
        self.render()

    # -------------------------------------------------------------- çizim
    def render(self, keep_positions: bool = False) -> None:
        """Diyagramı kurar.

        `keep_positions` yalnız görünüm değişimlerinde (kolon göster/gizle)
        True verilir; kullanıcının elle taşıdığı kutular yerinde kalsın diye.
        """
        uni = self.current_universe()
        self._fill_contexts(uni)

        tables, joins = (D.build_graph(uni) if uni is not None else ({}, []))
        self._tables = tables
        self._joins = D.context_filter(uni, self.current_context(), joins)

        if keep_positions:
            eski = dict(self.view.node_positions())
        else:
            eski, self._manual = {}, set()

        specs = self._node_specs()
        if specs:
            boyut = {s.name: D.node_size(s, self._metrics) for s in specs}
            yerler = D.star_layout(boyut, self._joins,
                                   T.px(D.SCHEMA_MARGIN), self._metrics.width)
            self._manual = {n for n in self._manual if n in yerler}
            for n in self._manual:
                if n in eski:
                    yerler[n] = eski[n]
            self._pos = yerler
            for s in specs:
                s.x, s.y = self._pos.get(s.name, (0.0, 0.0))
                s.pinned = s.name in self._manual

        self.view.set_empty_text(self._empty_text(uni))
        self.view.set_model(D.DiagramModel(
            nodes=specs,
            edges=[D.EdgeSpec(left=j["left"], right=j["right"],
                              cardinality=j.get("cardinality", ""),
                              outer=(j["outerType"] if D.is_outer(j) else ""),
                              shortcut=bool(j.get("shortcut")),
                              tooltip=self._join_tip(j))
                   for j in self._joins],
            metrics=self._metrics, variant="schema"))
        if not keep_positions:
            self.view.zoom_fit()
        # Seçim sahnede korunduysa ayrıntı panosu da onunla tutarlı kalsın
        self._select(self.view.selected_name())
        self._summary(uni, tables, joins)

    def _fill_contexts(self, uni) -> None:
        adlar = [t("schema.all_contexts")] + [
            c.get("name", "") for c in (getattr(uni, "contexts", None) or [])]
        onceki = self.ctx_box.currentText()
        self.ctx_box.blockSignals(True)
        self.ctx_box.clear()
        self.ctx_box.addItems(adlar)
        self.ctx_box.setCurrentIndex(adlar.index(onceki) if onceki in adlar else 0)
        self.ctx_box.blockSignals(False)
        self.ctx_box.setEnabled(len(adlar) > 1)

    def _node_specs(self) -> list[D.NodeSpec]:
        """Tablo kutularının içeriğini kurar (kolonlar, rozet, derece)."""
        show = self.cols_check.isChecked()
        m = self._metrics
        derece = {n: 0 for n in self._tables}
        for j in self._joins:
            derece[j["left"]] += 1
            derece[j["right"]] += 1

        out: list[D.NodeSpec] = []
        for name, ti in self._tables.items():
            cols = ti.get("columns") or []
            gosterilen = cols[:m.max_cols] if show else []
            out.append(D.NodeSpec(
                name=name,
                kind=(ti.get("kind") or "database"),
                columns=[D.ColumnRow(
                    name=str(c.get("name", "")),
                    data_type=str(c.get("dataType", "") or ""),
                    primary_key=bool(c.get("primaryKey")),
                    visible=bool(c.get("visible", True)),
                    nullable=bool(c.get("nullable", True)),
                    calculated=bool(c.get("calculated")),
                ) for c in gosterilen],
                hidden_count=(len(cols) - len(gosterilen)) if show else 0,
                degree=derece.get(name, 0),
                # Üçten çok join'i olan tablo yıldızın göbeğidir; vurgulu
                # zemin onu kalabalıkta bir bakışta buldurur.
                hub=derece.get(name, 0) >= 3,
                pinned=name in self._manual,
                tooltip=self._table_tip(name, ti, derece.get(name, 0)),
            ))
        return out

    def _table_tip(self, name: str, ti: dict, derece: int) -> str:
        satir = [name]
        tur = ti.get("kind") or ""
        if tur:
            satir.append(f'{t("schema.kind")}: {tur}')
        if ti.get("aliasOf"):
            satir.append(f'{t("schema.alias_of")}: {ti["aliasOf"]}')
        pk = ti.get("primaryKey") or []
        if pk:
            satir.append(f'{t("schema.pk")}: {", ".join(pk)}')
        satir.append(f'{len(ti.get("columns") or [])} {t("unidet.columns")}')
        if derece:
            satir.append(f'{derece} {t("diag.joins_n")}')
        if derece >= 3:
            satir.append(t("diag.hub"))
        if name in self._manual:
            satir.append(t("diag.pinned"))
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

    def _empty_text(self, uni) -> str:
        if uni is not None:
            return t("schema.empty")
        return (t("schema.need_content")
                if getattr(self.result, "universe_defs", None) else t("uni.none"))

    def _summary(self, uni, tables: dict, joins: list) -> None:
        """Alt özet satırı: N tablo · N join · N PK · N kolon · N context."""
        if uni is None:
            # Tuvalin ortası zaten aynı cümleyi yazıyor; şeritte tekrarı
            # ekranda iki kez aynı metin demekti.
            self.set_metric("")
            self.strip.set_items([])
            self.strip.setVisible(False)
            return
        self.strip.setVisible(True)
        n_pk = sum(1 for ti in tables.values() if ti.get("primaryKey"))
        n_col = sum(len(ti.get("columns") or []) for ti in tables.values())
        ogeler = [("table", f'{len(tables)} {t("unidet.tables")}'),
                  ("shuffle", f'{len(joins)} join'),
                  ("lock", f'{n_pk} {t("schema.with_pk")}'),
                  ("list_check", f'{n_col} {t("unidet.columns")}')]
        if uni.contexts:
            ogeler.append(("layers", f'{len(uni.contexts)} '
                                     f'{t("diag.contexts_n")}'))
        self.strip.set_items(ogeler)
        self.set_metric(str(len(tables)))
        self._on_status(self.strip.text())

    # ---------------------------------------------------------- etkileşim
    def _select(self, name: str) -> None:
        """Seçili tablonun tüm üst verisini ve kısıtlarını sağ panele döker."""
        self.detail.show_table(self.current_universe(), name)

    def _node_moved(self, name: str, x: float, y: float) -> None:
        self._pos[name] = (x, y)
        self._manual.add(name)
        self.view.set_pinned(name, True)

    def auto_arrange(self) -> None:
        """Elle taşımaları unutup yerleşimi baştan kurar (IDT auto-arrange gibi)."""
        self._manual.clear()
        self.render()

    # ------------------------------------------------------- dışa aktarma
    def export_mermaid(self, path: str = "") -> bool:
        """Şemayı Mermaid metni olarak kaydeder (belgeye yapıştırılabilir).

        `.wiuni` seçilirse universe+şema dışa aktarıcısına devredilir — aynı
        diyalogdan hem belgeye hem başka bir makineye taşınabilsin diye.
        """
        uni = self.current_universe()
        if uni is None:
            QMessageBox.information(self, t("app.title"), self._empty_text(uni))
            return False
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self, t("schema.export"),
                f"{os.path.splitext(uni.name)[0]}_sema.mmd",
                f'Mermaid (*.mmd);;Markdown (*.md);;'
                f'{t("uni.file_type")} (*.wiuni);;{t("dlg.all_files")} (*.*)')
        if not path:
            return False
        if path.lower().endswith((".wiuni", ".json")):
            if self._on_export_universes is None:
                QMessageBox.information(self, t("app.title"), t("uni.none"))
                return False
            self._on_export_universes(path)
            return True
        try:
            metin = D.to_mermaid(uni, self.current_context())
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
        """Diyagramı PNG ya da SVG olarak yazar (sunum/belge için)."""
        if not self.view.node_names():
            QMessageBox.information(self, t("app.title"),
                                    self._empty_text(self.current_universe()))
            return False
        uni = self.current_universe()
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self, t("diag.image_title"),
                f"{os.path.splitext(uni.name)[0] if uni else 'sema'}_sema.png",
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
        """`.wiuni` dosyasındaki universe/şema bilgisini uygulamaya yükletir."""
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
        self._metrics = D.schema_metrics()
        self.view.restyle()
        self.detail.restyle()
        self.strip.restyle()
        self.render(keep_positions=True)
