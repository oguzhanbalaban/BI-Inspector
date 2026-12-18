"""Ana sayfa — kokpit, başlatıcı değil.

TASARIM KARARI (17.12.2026)
    Eski ana sayfa, üçlü ızgarada SEKİZ AYNI KARTTI. Sekiz eşit ağırlıklı
    kart hiçbir şey söylemez: bakan göz hangisinin önemli olduğunu
    bilemediği için hepsini tek tek okumak zorunda kalır. Üstelik "her şeyi
    aynı yuvarlak karta koymak" üretilmiş arayüzlerin en bilinen tiki.

    Yeni düzen bilgiye göre ağırlık veriyor:
      1. DURUM — şu an ne yüklü? Sayı başta, kaynak altında. Hiçbir şey
         yüklü değilse burası bir davet olur.
      2. İKİ ANA İŞ — bu uygulama iki şey için açılır: bir arşivi incelemek
         ya da CMS'ten taşımak. İkisi büyük, geri kalanı değil.
      3. GERİ KALAN — tek satırlık sade kısayollar, kart değil.
      4. SON AÇILANLAR — zaten tutulan veri; menüde saklıydı, burada işe
         yarıyor.
"""

from __future__ import annotations

import os
import time
from typing import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QLabel, QSizePolicy, QWidget,
)

from .. import icons
from .. import tokens as T
from .. import widgets as W
from ...ui.i18n import t


class _HeroCard(QFrame):
    """Büyük iş kartı — simge, başlık, bir cümle açıklama."""

    clicked = Signal()

    def __init__(self, icon_name: str, title: str, desc: str, parent=None):
        super().__init__(parent)
        self._icon = icon_name
        self._hover = False
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        lay = W.vbox(self, gap=T.SP.sm,
                     margins=(T.SP.lg, T.SP.lg, T.SP.lg, T.SP.lg))
        self.icon_label = QLabel(self)
        lay.addWidget(self.icon_label)
        lay.addSpacing(T.px(T.SP.xs))
        self.title_label = W.label(title, "subtitle")
        lay.addWidget(self.title_label)
        # Sert satır sonları (eski Tk metinleri) kartın asgari genişliğini
        # çiviliyor; sarmaya bırakıyoruz.
        self.desc_label = W.label(" ".join(desc.split()), "faint", wrap=True)
        self.desc_label.setTextInteractionFlags(Qt.NoTextInteraction)
        self.desc_label.setMinimumWidth(T.px(120))
        lay.addWidget(self.desc_label)
        self.restyle()

    def mousePressEvent(self, _e):
        self.clicked.emit()

    def enterEvent(self, _e):
        self._hover = True
        self.restyle()

    def leaveEvent(self, _e):
        self._hover = False
        self.restyle()

    def restyle(self):
        p = T.palette()
        bg = p.accent_tint if self._hover else p.surface
        bd = p.accent_line if self._hover else p.line
        self.setStyleSheet(
            f"QFrame{{background:{bg};border:{max(1, T.px(1))}px solid {bd};"
            f"border-radius:{T.px(T.R.card)}px;}}")
        for lb, col in ((self.title_label, p.ink), (self.desc_label, p.ink_2)):
            lb.setStyleSheet(f"color:{col};background:transparent;border:0;")
        self.icon_label.setPixmap(icons.pixmap(
            self._icon, T.px(26), p.accent, self.devicePixelRatioF(), 1.9))
        self.icon_label.setStyleSheet("background:transparent;border:0;")


class _Shortcut(QFrame):
    """Tek satırlık kısayol — kart değil, bilinçli olarak hafif."""

    clicked = Signal()

    def __init__(self, icon_name: str, title: str, desc: str = "", parent=None):
        super().__init__(parent)
        self._icon = icon_name
        self._hover = False
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(T.px(38))
        lay = W.hbox(self, gap=T.SP.md, margins=(T.SP.sm, 0, T.SP.sm, 0))
        self.icon_label = QLabel(self)
        self.icon_label.setFixedWidth(T.px(22))
        lay.addWidget(self.icon_label)
        # Başlık sütunu SABİT: her satırın açıklaması aynı x'ten başlasın.
        # Değişken genişlikte altı satır, altı farklı hizada açıklama demekti.
        self.title_label = W.label(title, "body")
        self.title_label.setTextInteractionFlags(Qt.NoTextInteraction)
        self.title_label.setFixedWidth(T.px(120))
        lay.addWidget(self.title_label)
        self._desc = " ".join((desc or "").split())
        self.desc_label = W.label(self._desc, "faint")
        self.desc_label.setTextInteractionFlags(Qt.NoTextInteraction)
        self.desc_label.setTextFormat(Qt.PlainText)
        # `setMinimumWidth(0)` yetmez: sarmasız bir QLabel'in
        # minimumSizeHint'i metnin TAM genişliği. Yatay ipucunu tamamen
        # yok sayıyoruz; metni zaten resizeEvent kısaltıyor.
        self.desc_label.setMinimumWidth(0)
        self.desc_label.setSizePolicy(QSizePolicy.Ignored,
                                      QSizePolicy.Preferred)
        self.desc_label.setToolTip(self._desc)
        lay.addWidget(self.desc_label, 1)
        self.restyle()

    def mousePressEvent(self, _e):
        self.clicked.emit()

    def resizeEvent(self, e):
        """Açıklama sığmıyorsa KISALTILIR; tam metin ipucunda kalır.

        Alternatifi, açıklamanın asgari genişliğiyle sayfayı yatay kaydırmaya
        zorlamaktı — 900 pikselde ana sayfa 335 piksel sağa kayıyordu.
        """
        super().resizeEvent(e)
        self._elide()

    def _elide(self):
        yer = max(0, self.desc_label.width())
        fm = QFontMetrics(self.desc_label.font())
        self.desc_label.setText(fm.elidedText(self._desc, Qt.ElideRight, yer))

    def enterEvent(self, _e):
        self._hover = True
        self.restyle()

    def leaveEvent(self, _e):
        self._hover = False
        self.restyle()

    def restyle(self):
        p = T.palette()
        self._elide()
        self.setStyleSheet(
            f"QFrame{{background:{p.surface_hi if self._hover else 'transparent'};"
            f"border-radius:{T.px(T.R.ctl)}px;}}")
        self.title_label.setStyleSheet(
            f"color:{p.accent if self._hover else p.ink};"
            "background:transparent;border:0;")
        self.desc_label.setStyleSheet(
            f"color:{p.ink_3};background:transparent;border:0;")
        self.icon_label.setPixmap(icons.pixmap(
            self._icon, T.px(16), p.accent if self._hover else p.ink_3,
            self.devicePixelRatioF(), 1.8))
        self.icon_label.setStyleSheet("background:transparent;border:0;")


class HomePage(W.Page):
    """Açılış sayfası."""

    def __init__(self, actions: dict[str, Callable], parent=None):
        super().__init__(t("page.home"), "", parent=parent)
        self._actions = actions
        self._cards: list = []
        self.set_title(t("home.heading"))
        self.set_subtitle(t("app.subtitle"))

        # ---------------------------------------------------------- durum
        self.state_card = W.Card(flat=False, pad=T.SP.lg)
        srow = W.hbox(gap=T.SP.lg)
        texts = W.vbox(gap=2)
        self.state_metric = W.label(t("home.no_data"), "metric")
        # Sarmalı: burada ya uzun bir dosya adı ya da bir cümle duruyor;
        # sarmasız bir etiket sayfanın asgari genişliğini 616 piksele
        # çiviliyor ve ana sayfa 900 pikselde yana kayıyordu.
        self.state_source = W.label("", "faint", wrap=True)
        texts.addWidget(self.state_metric)
        texts.addWidget(self.state_source)
        srow.addLayout(texts, 1)
        self.state_btn = W.button(t("page.analysis"), "primary", "table",
                                  lambda: self._fire("analysis"))
        self.state_btn.setVisible(False)
        srow.addWidget(self.state_btn, 0, Qt.AlignVCenter)
        self.state_card.add_layout(srow)
        self.state_detail = W.label("", "muted", wrap=True)
        self.state_card.add(self.state_detail)
        self.add(self.state_card)

        # ------------------------------------------------------ iki ana iş
        self.add(W.label(t("home.start"), "label"))
        heroes = QWidget(self)
        hg = QGridLayout(heroes)
        hg.setContentsMargins(0, 0, 0, 0)
        hg.setHorizontalSpacing(T.px(T.SP.md))
        for i, (icon_name, key, tkey) in enumerate((
                ("file", "import", "home.import"),
                ("download", "cms", "home.cms"))):
            card = _HeroCard(icon_name, t(tkey + ".title"), t(tkey + ".desc"),
                             heroes)
            card.clicked.connect(lambda k=key: self._fire(k))
            hg.addWidget(card, 0, i)
            hg.setColumnStretch(i, 1)
            self._cards.append(card)
        self.add(heroes)

        # --------------------------------------------- kısayollar + son açılan
        cols = QWidget(self)
        cl = W.hbox(cols, gap=T.SP.xl)

        left = W.vbox(gap=T.SP.xs)
        left.addWidget(W.label(t("nav.analysis"), "label"))
        for icon_name, key, tkey in (
                ("layers", "universes", "home.universes"),
                ("impact", "impact", "home.impact"),
                ("note", "notes", "home.notes"),
                ("upload", "restore", "home.restore"),
                ("folder_new", "newproj", "home.newproj"),
                ("folder_open", "openproj", "home.openproj")):
            title = t(tkey + ".title") if t(tkey + ".title") != tkey + ".title" \
                else t(tkey)
            desc = t(tkey + ".desc") if t(tkey + ".desc") != tkey + ".desc" else ""
            row = _Shortcut(icon_name, title, desc, cols)
            row.clicked.connect(lambda k=key: self._fire(k))
            left.addWidget(row)
            self._cards.append(row)
        left.addStretch(1)
        cl.addLayout(left, 3)

        right = W.vbox(gap=T.SP.xs)
        head = W.hbox(gap=T.SP.sm)
        head.addWidget(W.label(t("home.recent"), "label"))
        head.addStretch(1)
        self.recent_clear_btn = W.button(t("common.clear"), "ghost", "",
                                         lambda: self._fire("recent_clear"))
        head.addWidget(self.recent_clear_btn)
        right.addLayout(head)
        self.recent_box = W.vbox(gap=T.SP.xs)
        right.addLayout(self.recent_box)
        right.addStretch(1)
        cl.addLayout(right, 2)
        self.add(cols)
        self.add_stretch()

    # ------------------------------------------------------------- davranış
    def _fire(self, key: str):
        fn = self._actions.get(key)
        if fn:
            fn()

    def set_state(self, result, source: str = ""):
        """Üstteki durum kartını tazeler."""
        if result is None or not getattr(result, "reports", None):
            self.state_metric.setText(t("home.no_data"))
            self.state_source.setText(t("empty.archive.body"))
            self.state_detail.setText("")
            self.state_btn.setVisible(False)
            return
        n_obj = len(result.all_objects)
        n_rep = len(result.reports)
        n_q = sum(len(r.queries) for r in result.reports)
        n_uni = len(getattr(result, "universe_defs", []) or [])
        self.state_metric.setText(f"{n_obj:,}".replace(",", " ") + "  "
                                  + t("summary.objects"))
        self.state_source.setText(os.path.basename(source) or source)
        self.state_source.setToolTip(source)
        parts = [f"{n_rep} {t('summary.reports')}",
                 f"{n_q} {t('summary.queries')}"]
        if n_uni:
            parts.append(f"{n_uni} {t('summary.universes')}")
        self.state_detail.setText("   ·   ".join(parts))
        self.state_btn.setVisible(True)

    def set_recent(self, paths, on_open: Callable[[str], None]):
        while self.recent_box.count():
            item = self.recent_box.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        if not paths:
            self.recent_box.addWidget(W.label(t("home.recent_empty"), "faint"))
            self.recent_clear_btn.setVisible(False)
            return
        self.recent_clear_btn.setVisible(True)
        for p in paths:
            try:
                when = time.strftime("%d.%m.%Y",
                                     time.localtime(os.path.getmtime(p)))
            except OSError:
                when = ""
            row = _Shortcut("file", os.path.basename(p), when)
            row.setToolTip(p)
            row.clicked.connect(lambda q=p: on_open(q))
            self.recent_box.addWidget(row)
            self._cards.append(row)

    def restyle(self):
        super().restyle()
        for c in self._cards:
            if c is not None:
                try:
                    c.restyle()
                except RuntimeError:        # silinmiş widget
                    pass
