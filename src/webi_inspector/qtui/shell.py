"""Uygulama kabuğu — kenar çubuğu, sayfa yuvası, durum çubuğu.

DÜZEN
    ┌──────────────────────────────────────────────────────────┐
    │ marka + açık kaynak                      pencere düğmeleri│  üst şerit
    ├────────────┬─────────────────────────────────────────────┤
    │ gezinme    │  sayfa başlığı            ölçüt             │
    │ (gruplu)   │  ───────────────────────────────────────    │
    │            │  kaydırılabilir gövde                       │
    │            │  ───────────────────────────────────────    │
    │            │  sabit komut çubuğu                         │
    ├────────────┴─────────────────────────────────────────────┤
    │ durum · kaynak        yoğunluk  ölçek  tema  dil         │  durum çubuğu
    └──────────────────────────────────────────────────────────┘

KENAR ÇUBUĞU KATLANIR: kısa/dar ekranlarda (canlıda görülen BO sunucusu
konsolu) yalnız simgeler kalır, sayfaya ~170 piksel daha yer açılır.
"""

from __future__ import annotations

from typing import Callable, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow,
    QProgressBar, QSizePolicy, QStackedWidget, QStatusBar, QWidget,
)

from . import icons
from . import tokens as T
from . import widgets as W
from ..ui.i18n import LANGUAGES, get_language, t

SIDEBAR_W = 232
SIDEBAR_MIN = 56


# ------------------------------------------------------------ gezinme satırı
class NavRow(QFrame):
    """Kenar çubuğu satırı — vurgu şeridi, simge, etiket, sayaç."""

    clicked = Signal(str)

    def __init__(self, key: str, text: str, icon_name: str, parent=None):
        super().__init__(parent)
        self.key, self._text, self._icon = key, text, icon_name
        self._active = False
        self._hover = False
        self._collapsed = False
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(T.px(34))

        lay = W.hbox(self, gap=T.SP.sm, margins=(0, 0, T.SP.md, 0))
        self.bar = QFrame(self)
        self.bar.setFixedWidth(T.px(3))
        self.bar.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        lay.addWidget(self.bar)
        self.icon_label = QLabel(self)
        self.icon_label.setFixedWidth(T.px(24))
        self.icon_label.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.icon_label)
        self.text_label = W.label(text, "body")
        self.text_label.setTextInteractionFlags(Qt.NoTextInteraction)
        lay.addWidget(self.text_label, 1)
        self.count_label = W.label("", "faint")
        self.count_label.setTextInteractionFlags(Qt.NoTextInteraction)
        lay.addWidget(self.count_label)
        self.restyle()

    def mousePressEvent(self, _e):
        self.clicked.emit(self.key)

    def enterEvent(self, _e):
        self._hover = True
        self.restyle()

    def leaveEvent(self, _e):
        self._hover = False
        self.restyle()

    def set_active(self, on: bool):
        self._active = on
        self.restyle()

    def set_count(self, value):
        self.count_label.setText(
            "" if value in (None, 0, "") else str(value))

    def set_collapsed(self, on: bool):
        self._collapsed = on
        self.text_label.setVisible(not on)
        self.count_label.setVisible(not on)
        self.setToolTip(self._text if on else "")

    def restyle(self):
        p = T.palette()
        if self._active:
            bg, fg, bar = p.accent_tint, p.accent, p.accent
            tint = p.accent
            font = "body_em"
        elif self._hover:
            bg, fg, bar = p.surface_hi, p.ink, "transparent"
            tint, font = p.ink, "body"
        else:
            bg, fg, bar = "transparent", p.ink_2, "transparent"
            tint, font = p.ink_2, "body"
        self.setStyleSheet(f"QFrame{{background:{bg};}}")
        self.bar.setStyleSheet(f"background:{bar};")
        self.text_label.setStyleSheet(
            f"color:{fg};background:transparent;{T.font_css(font)}")
        self.count_label.setStyleSheet(
            f"color:{p.accent if self._active else p.ink_3};"
            f"background:transparent;{T.font_css('small')}")
        self.icon_label.setPixmap(icons.pixmap(
            self._icon, T.px(17), tint, self.devicePixelRatioF(), 1.8))
        self.icon_label.setStyleSheet("background:transparent;")


class Sidebar(QFrame):
    """Gruplu gezinme."""

    selected = Signal(str)
    toggled = Signal(bool)

    def __init__(self, groups: Sequence[tuple[str, Sequence[tuple[str, str, str]]]],
                 parent=None):
        super().__init__(parent)
        self.setObjectName("Rail")
        self.setFixedWidth(T.px(SIDEBAR_W))
        self._rows: dict[str, NavRow] = {}
        self._group_labels: list[QLabel] = []
        self._collapsed = False
        self._active = ""

        lay = W.vbox(self, gap=0)

        # --- marka --------------------------------------------------------
        brand = QWidget(self)
        bl = W.hbox(brand, gap=T.SP.sm,
                    margins=(T.SP.md, T.SP.lg, T.SP.md, T.SP.md))
        self.mark = QLabel(brand)
        self.mark.setFixedSize(T.px(26), T.px(26))
        bl.addWidget(self.mark)
        names = W.vbox(gap=0)
        self.brand_name = W.label(t("app.title"), "subtitle")
        self.brand_sub = W.label(t("nav.brand_sub"), "faint")
        names.addWidget(self.brand_name)
        names.addWidget(self.brand_sub)
        bl.addLayout(names, 1)
        lay.addWidget(brand)
        self.brand_box = brand
        lay.addWidget(W.hair())

        # --- satırlar ------------------------------------------------------
        body = QWidget(self)
        self.body_lay = W.vbox(body, gap=0, margins=(0, T.SP.sm, 0, T.SP.sm))
        for title, items in groups:
            gl = W.label(title, "label")
            gl.setContentsMargins(T.px(T.SP.lg), T.px(T.SP.md),
                                  T.px(T.SP.md), T.px(T.SP.xs))
            self.body_lay.addWidget(gl)
            self._group_labels.append(gl)
            for key, text, icon_name in items:
                row = NavRow(key, text, icon_name, body)
                row.clicked.connect(self.selected.emit)
                self.body_lay.addWidget(row)
                self._rows[key] = row
        self.body_lay.addStretch(1)
        lay.addWidget(body, 1)

        # --- alt -----------------------------------------------------------
        lay.addWidget(W.hair())
        foot = QWidget(self)
        fl = W.hbox(foot, gap=T.SP.xs, margins=(T.SP.sm, T.SP.xs, T.SP.sm, T.SP.xs))
        self.btn_collapse = W.icon_button(
            "caret_left", t("nav.collapse"), self.toggle_collapsed)
        fl.addWidget(self.btn_collapse)
        fl.addStretch(1)
        self.btn_settings = W.icon_button("settings", t("menu.settings"))
        fl.addWidget(self.btn_settings)
        lay.addWidget(foot)
        self.restyle()

    # -- durum -------------------------------------------------------------
    def set_active(self, key: str):
        self._active = key
        for k, row in self._rows.items():
            row.set_active(k == key)

    def set_count(self, key: str, value):
        if key in self._rows:
            self._rows[key].set_count(value)

    def has(self, key: str) -> bool:
        return key in self._rows

    def toggle_collapsed(self):
        self.set_collapsed(not self._collapsed)

    def set_collapsed(self, on: bool):
        self._collapsed = on
        self.setFixedWidth(T.px(SIDEBAR_MIN if on else SIDEBAR_W))
        for row in self._rows.values():
            row.set_collapsed(on)
        for gl in self._group_labels:
            gl.setVisible(not on)
        self.brand_name.setVisible(not on)
        self.brand_sub.setVisible(not on)
        self.btn_collapse.setIcon(
            icons.icon("caret_right" if on else "caret_left", 16))
        self.btn_collapse.setToolTip(t("nav.expand") if on else t("nav.collapse"))
        self.toggled.emit(on)

    def restyle(self):
        p = T.palette()
        self.mark.setPixmap(icons.pixmap("layers", T.px(24), p.accent,
                                         self.devicePixelRatioF(), 1.9))
        for row in self._rows.values():
            row.restyle()


# ------------------------------------------------------------ komut paleti
class CommandPalette(QFrame):
    """Ctrl+K — her sayfaya ve her komuta tek kutudan ulaşım.

    On iki sayfalı bir uygulamada menüde gezinmek yerine adını yazmak
    hem daha hızlı hem de klavyeyle çalışanlar için erişilebilir.
    """

    chosen = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Surface")
        self.setWindowFlags(Qt.Popup)
        self._items: list[tuple[str, str, str]] = []   # (id, etiket, grup)
        lay = W.vbox(self, gap=T.SP.sm,
                     margins=(T.SP.md, T.SP.md, T.SP.md, T.SP.md))
        self.box = QLineEdit(self)
        self.box.setPlaceholderText(t("palette.hint"))
        self.box.textChanged.connect(self._filter)
        self.box.returnPressed.connect(self._accept)
        lay.addWidget(self.box)
        self.list = QListWidget(self)
        self.list.itemActivated.connect(lambda _i: self._accept())
        self.list.setFixedHeight(T.px(300))
        lay.addWidget(self.list)
        self.setFixedWidth(T.px(460))

    def load(self, items: Sequence[tuple[str, str, str]]):
        self._items = list(items)

    def popup(self, anchor: QWidget):
        self.box.clear()
        self._filter("")
        g = anchor.geometry()
        pos = anchor.mapToGlobal(g.topLeft())
        self.move(pos.x() + (g.width() - self.width()) // 2, pos.y() + T.px(90))
        self.show()
        self.box.setFocus()

    def _filter(self, term: str):
        term = (term or "").strip().lower()
        self.list.clear()
        for ident, label_, group in self._items:
            if term and term not in label_.lower() and term not in group.lower():
                continue
            it = QListWidgetItem(f"{label_}      {group}")
            it.setData(Qt.UserRole, ident)
            self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _accept(self):
        it = self.list.currentItem()
        if it is not None:
            self.chosen.emit(it.data(Qt.UserRole))
        self.hide()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Down, Qt.Key_Up):
            row = self.list.currentRow() + (1 if e.key() == Qt.Key_Down else -1)
            self.list.setCurrentRow(max(0, min(self.list.count() - 1, row)))
            return
        if e.key() == Qt.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(e)


# ------------------------------------------------------------- durum çubuğu
class StatusStrip(QStatusBar):
    """Durum metni + ilerleme + görünüm denetimleri."""

    theme_changed = Signal(str)
    scale_changed = Signal(float)
    density_changed = Signal(str)
    language_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizeGripEnabled(True)

        left = QWidget(self)
        ll = W.hbox(left, gap=T.SP.sm, margins=(T.SP.sm, 0, 0, 0))
        self.dot = W.StatusDot("ok")
        ll.addWidget(self.dot)
        self.text_label = W.label("", "faint")
        ll.addWidget(self.text_label)
        self.addWidget(left, 1)

        self.progress = QProgressBar(self)
        self.progress.setFixedWidth(T.px(170))
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        self.addPermanentWidget(self.progress)

        self.source_label = W.label("", "faint")
        self.source_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.addPermanentWidget(self.source_label)

        self.density = W.Segmented(
            [("compact", t("view.dense")), ("cozy", t("view.cozy")),
             ("comfy", t("view.roomy"))], T.density())
        self.density.changed.connect(self.density_changed.emit)
        self.addPermanentWidget(self.density)

        self.btn_zoom_out = W.icon_button("minus", t("view.zoom_out"))
        self.zoom_label = W.label("100%", "faint")
        self.zoom_label.setFixedWidth(T.px(40))
        self.zoom_label.setAlignment(Qt.AlignCenter)
        self.btn_zoom_in = W.icon_button("plus", t("view.zoom_in"))
        self.btn_zoom_out.clicked.connect(lambda: self._step_zoom(-1))
        self.btn_zoom_in.clicked.connect(lambda: self._step_zoom(+1))
        for w in (self.btn_zoom_out, self.zoom_label, self.btn_zoom_in):
            self.addPermanentWidget(w)

        self.lang = W.Segmented([(c, n) for c, n in LANGUAGES],
                                get_language())
        self.lang.changed.connect(self.language_changed.emit)
        self.addPermanentWidget(self.lang)

        self.btn_theme = W.icon_button("contrast", t("view.theme"))
        self.btn_theme.clicked.connect(
            lambda: self.theme_changed.emit("light" if T.is_dark() else "dark"))
        self.addPermanentWidget(self.btn_theme)

        self.refresh_zoom()

    def _step_zoom(self, direction: int):
        steps = list(T.SCALE_STEPS)
        cur = T.scale()
        idx = min(range(len(steps)), key=lambda i: abs(steps[i] - cur))
        idx = max(0, min(len(steps) - 1, idx + direction))
        self.scale_changed.emit(steps[idx])

    def refresh_zoom(self):
        self.zoom_label.setText(f"{int(round(T.scale() * 100))}%")

    def set_status(self, text: str, tone: str = "ok"):
        self.text_label.setText(text)
        self.dot.set_tone(tone)

    def set_source(self, text: str):
        self.source_label.setText(text)
        self.source_label.setToolTip(text)

    def set_progress(self, done: int | None, total: int | None):
        if done is None or not total:
            self.progress.setVisible(False)
            return
        self.progress.setVisible(True)
        self.progress.setRange(0, int(total))
        self.progress.setValue(int(done))


# ------------------------------------------------------------- ana pencere
class Shell(QMainWindow):
    """Sayfaları barındıran pencere."""

    page_changed = Signal(str)

    def __init__(self, groups, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("app.title"))

        central = QWidget(self)
        central.setObjectName("Canvas")
        root = W.hbox(central, gap=0)

        self.sidebar = Sidebar(groups, central)
        self.sidebar.selected.connect(self.show_page)
        root.addWidget(self.sidebar)
        root.addWidget(W.hair(vertical=True))

        self.stack = QStackedWidget(central)
        root.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.status = StatusStrip(self)
        self.setStatusBar(self.status)

        self.palette_box = CommandPalette(self)
        self.palette_box.chosen.connect(self._palette_pick)
        QShortcut(QKeySequence("Ctrl+K"), self,
                  lambda: self.palette_box.popup(self))

        self._pages: dict[str, QWidget] = {}
        self._page_actions: dict[str, Callable] = {}
        self._current = ""
        self._fit_to_screen()

    def _fit_to_screen(self):
        """Pencere EKRANDAN BÜYÜK OLMASIN.

        Canlıda bulunan hata: kısa ekranlı bir BO sunucusu konsolunda
        pencerenin altı ekranın dışında kalıyor, oradaki düğmeye
        ulaşılamıyordu. İstenen boy ekrana kırpılıyor.
        """
        scr = self.screen().availableGeometry()
        w = max(900, min(T.px(1280), scr.width() - 40))
        h = max(560, min(T.px(840), scr.height() - 60))
        self.resize(w, h)
        self.setMinimumSize(min(880, w), min(540, h))
        self.move(scr.x() + (scr.width() - w) // 2,
                  scr.y() + max(0, (scr.height() - h) // 2))

    # -- sayfalar ----------------------------------------------------------
    def add_page(self, key: str, page: QWidget):
        self._pages[key] = page
        self.stack.addWidget(page)
        return page

    def page(self, key: str) -> QWidget | None:
        return self._pages.get(key)

    def pages(self) -> dict[str, QWidget]:
        return dict(self._pages)

    def current_key(self) -> str:
        return self._current

    def show_page(self, key: str):
        page = self._pages.get(key)
        if page is None:
            return
        self._current = key
        self.stack.setCurrentWidget(page)
        if self.sidebar.has(key):
            self.sidebar.set_active(key)
        hook = getattr(page, "on_show", None)
        if callable(hook):
            hook()
        self.page_changed.emit(key)

    # -- komut paleti ------------------------------------------------------
    def load_palette(self, entries: Sequence[tuple[str, str, str]],
                     actions: dict[str, Callable] | None = None):
        self.palette_box.load(entries)
        self._page_actions = dict(actions or {})

    def _palette_pick(self, ident: str):
        fn = self._page_actions.get(ident)
        if fn is not None:
            fn()
        else:
            self.show_page(ident)

    # -- bildirim ----------------------------------------------------------
    def toast(self, text: str, tone: str = "ok"):
        W.Toast(self, text, tone)

    def restyle(self):
        self.sidebar.restyle()
        self.status.density.restyle()
        self.status.lang.restyle()
        self.status.refresh_zoom()
        for p in self._pages.values():
            fn = getattr(p, "restyle", None)
            if callable(fn):
                fn()
