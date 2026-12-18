"""Yeniden kullanılan arayüz parçaları.

Bütün sayfalar bunlardan kurulur. Amaç tek tip bir dil: aynı iş her yerde
aynı görünsün, bir parçayı düzeltmek her yeri düzeltsin.

YAZIM KURALI: etiketler BÜYÜK HARFLE yazılmaz. Eski tema her etikete
`.upper()` uyguluyordu; büyük harf okuma hızını düşürür ve Türkçede
"İ/ı" sorununu davet eder. Cümle düzeni kullanılıyor.
"""

from __future__ import annotations

import re

from typing import Callable, Sequence

from PySide6.QtCore import QRect, QEasingCurve, QPropertyAnimation, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QGraphicsOpacityEffect,
    QGridLayout, QHBoxLayout, QLabel, QPushButton, QRadioButton,
    QLayout, QScrollArea, QSizePolicy, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

from . import icons
from . import tokens as T
from .style import ui_font


# ----------------------------------------------------------------- yardımcı
# Eski Tk arayüzü simge yerine EMOJİ kullanıyordu ("🔓 İçeriği Oku"). Qt'de
# gerçek vektör simge çiziyoruz; metinde kalan emoji ikinci bir simge gibi
# görünüyor ve renkli emoji yazı tipiyle çiziliyor. Baştaki simgeyi atıyoruz.
_ICON_CHARS = (
    "\U0001F000-\U0001FAFF"      # emoji blokları
    "\u2190-\u21FF"              # oklar
    "\u2300-\u27BF"              # çeşitli teknik/dingbat
    "\u2B00-\u2BFF"
    "\u25A0-\u25FF"              # geometrik şekiller (◧ ◨)
    "\u2713\u2714\u2717\u2718\u26A0\uFE0F\u20E3"
)
_LEAD_ICON = re.compile(f"^[{_ICON_CHARS}\\s]+")


def strip_icon(text: str) -> str:
    """Metnin BAŞINDAKİ simge/emoji karakterlerini atar."""
    return _LEAD_ICON.sub("", text or "").strip()


def hbox(parent=None, gap: int | None = None, margins=(0, 0, 0, 0)) -> QHBoxLayout:
    lay = QHBoxLayout(parent)
    lay.setSpacing(T.px(T.SP.sm if gap is None else gap))
    lay.setContentsMargins(*[T.px(m) for m in margins])
    return lay


def vbox(parent=None, gap: int | None = None, margins=(0, 0, 0, 0)) -> QVBoxLayout:
    lay = QVBoxLayout(parent)
    lay.setSpacing(T.px(T.SP.sm if gap is None else gap))
    lay.setContentsMargins(*[T.px(m) for m in margins])
    return lay


def label(text: str = "", role: str = "body", wrap: bool = False,
          parent=None) -> QLabel:
    """Rol adı QSS'teki nesne adına çevrilir (body → düz)."""
    lb = QLabel(text, parent)
    names = {"display": "Display", "title": "Title", "subtitle": "Subtitle",
             "muted": "Muted", "faint": "Faint", "label": "Label",
             "metric": "Metric", "mono": "Mono", "danger": "Danger",
             "ok": "Ok", "warn": "Warn"}
    if role in names:
        lb.setObjectName(names[role])
    elif role in ("body_em", "mono_em"):
        lb.setFont(ui_font(role))
    lb.setWordWrap(wrap)
    if wrap:
        # Sarılan bir QLabel `minimumSizeHint()` olarak metnin DOĞAL satır
        # boyunu bildirebiliyor (ölçüldü: tek bir yol metni 1872 px); bu da
        # pencerenin asgari genişliğini çivileyip denetimleri ekran dışına
        # itiyor. Açık bir asgari genişlik ipucunun yerine geçer.
        lb.setMinimumWidth(T.px(140))
    lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lb


def hair(vertical: bool = False, parent=None) -> QFrame:
    fr = QFrame(parent)
    fr.setObjectName("HairV" if vertical else "Hair")
    fr.setFrameShape(QFrame.NoFrame)
    if vertical:
        fr.setFixedWidth(max(1, T.px(1)))
        fr.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
    else:
        fr.setFixedHeight(max(1, T.px(1)))
        fr.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    return fr


def spacer(w: int = 0, h: int = 0) -> QWidget:
    sp = QWidget()
    sp.setFixedSize(T.px(w) if w else 0, T.px(h) if h else 0)
    if not w:
        sp.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    return sp


def stretch() -> QWidget:
    sp = QWidget()
    sp.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    sp.setAttribute(Qt.WA_TransparentForMouseEvents, True)
    return sp


def button(text: str = "", kind: str = "", icon_name: str = "",
           on_click: Callable | None = None, tip: str = "",
           parent=None) -> QPushButton:
    """kind: '' (ikincil) | 'primary' | 'danger' | 'ghost' | 'icon'."""
    b = QPushButton(strip_icon(text), parent)
    if kind:
        b.setProperty("kind", kind)
    if icon_name:
        # Simge rengi düğmenin zeminine göre seçilir; yoksa birincil düğmede
        # koyu simge koyu zeminde kaybolur.
        p = T.palette()
        tint = {"primary": p.ink_on_accent, "danger": p.danger}.get(kind, p.ink_2)
        # Yalnız BİRİNCİL düğmede simge rengi sabit: zemini dolu olduğu için
        # Qt'nin sönük/etkin tonlamasi orada okunmaz hale geliyor. Tehlike
        # düğmesinin zemini açık, sönükken simgesi de sönmeli.
        b.setIcon(icons.icon(icon_name, 16, tint, states=kind != "primary"))
        b.setIconSize(icons.size_hint(16))
    if tip:
        b.setToolTip(strip_icon(tip))
    if on_click:
        b.clicked.connect(on_click)
    b.setCursor(Qt.PointingHandCursor)
    return b


def icon_button(icon_name: str, tip: str = "", on_click: Callable | None = None,
                checkable: bool = False, parent=None) -> QPushButton:
    b = button("", "icon", icon_name, on_click, tip, parent)
    b.setCheckable(checkable)
    return b


def set_enabled_deep(widget: QWidget, on: bool) -> None:
    """Bir kabın içindeki tüm denetimleri etkinleştirir/söndürür."""
    for ch in widget.findChildren(QWidget):
        ch.setEnabled(on)
    widget.setEnabled(on)


# -------------------------------------------------------------------- rozet
class Badge(QLabel):
    """Küçük durum etiketi. tone: neutral | accent | ok | warn | danger |
    measure | info."""

    def __init__(self, text: str = "", tone: str = "neutral", parent=None):
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignCenter)
        self._tone = tone
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.restyle()

    def set_tone(self, tone: str):
        self._tone = tone
        self.restyle()

    def restyle(self):
        p = T.palette()
        table = {
            "neutral": (p.surface_alt, p.ink_2, p.line),
            "accent": (p.accent_tint, p.accent, p.accent_line),
            "ok": (p.surface_alt, p.ok, p.line),
            "warn": (p.surface_alt, p.warn, p.line),
            "danger": (p.danger_tint, p.danger, p.danger),
            "info": (p.surface_alt, p.info, p.line),
            "measure": (p.measure_bg, p.measure_fg, p.measure_line),
        }
        bg, fg, ln = table.get(self._tone, table["neutral"])
        self.setStyleSheet(
            f"background:{bg}; color:{fg};"
            f"border:{max(1, T.px(1))}px solid {ln};"
            f"border-radius:{T.px(9)}px;"
            f"padding:{T.px(2)}px {T.px(T.SP.sm)}px;"
            f"{T.font_css('label')}")


class StatusDot(QWidget):
    """Durum noktası — bağlı / çalışıyor / hata."""

    def __init__(self, tone: str = "neutral", parent=None):
        super().__init__(parent)
        self._tone = tone
        self.setFixedSize(T.px(10), T.px(10))

    def set_tone(self, tone: str):
        self._tone = tone
        self.update()

    def paintEvent(self, _e):
        p = T.palette()
        col = {"ok": p.ok, "warn": p.warn, "danger": p.danger,
               "accent": p.accent, "busy": p.accent}.get(self._tone, p.ink_3)
        pr = QPainter(self)
        pr.setRenderHint(QPainter.Antialiasing, True)
        pr.setPen(Qt.NoPen)
        pr.setBrush(QColor(col))
        d = min(self.width(), self.height()) - T.px(3)
        pr.drawEllipse(self.rect().center(), d // 2, d // 2)


# --------------------------------------------------------------------- kart
class Card(QFrame):
    """Panel. Başlık satırı isteğe bağlı; eylemler sağda durur.

    `body` düzenine içerik eklemek için `.body` kullanılır.
    """

    def __init__(self, title: str = "", subtitle: str = "", *,
                 actions: Sequence[QWidget] = (), flat: bool = False,
                 pad: int = T.SP.lg, parent=None):
        super().__init__(parent)
        self.setObjectName("SurfaceFlat" if flat else "Surface")
        outer = vbox(self, gap=T.SP.md, margins=(pad, pad, pad, pad))

        self.head: QWidget | None = None
        if title or subtitle or actions:
            self.head = QWidget(self)
            hl = hbox(self.head, gap=T.SP.md)
            texts = vbox(gap=2)
            if title:
                self.title_label = label(title, "subtitle")
                texts.addWidget(self.title_label)
            if subtitle:
                self.subtitle_label = label(subtitle, "faint", wrap=True)
                texts.addWidget(self.subtitle_label)
            hl.addLayout(texts, 1)
            for a in actions:
                hl.addWidget(a, 0, Qt.AlignTop)
            outer.addWidget(self.head)

        self.body = vbox(gap=T.SP.md)
        outer.addLayout(self.body, 1)

    def add(self, *widgets: QWidget):
        for w in widgets:
            self.body.addWidget(w)
        return self

    def add_head(self, w: QWidget, index: int = -1):
        """Başlık satırına widget koyar (sayaç, rozet, küçük düğme)."""
        if self.head is None:
            return None
        lay = self.head.layout()
        if index < 0:
            lay.addWidget(w, 0, Qt.AlignVCenter)
        else:
            lay.insertWidget(index, w)
        return w

    def add_layout(self, lay: QLayout, stretch_: int = 0):
        self.body.addLayout(lay, stretch_)
        return self


class Banner(QFrame):
    """Ortam/durum şeridi — simge + metin, tona göre renklenir."""

    def __init__(self, text: str = "", tone: str = "info", parent=None):
        super().__init__(parent)
        self._tone = tone
        lay = hbox(self, gap=T.SP.md,
                   margins=(T.SP.md, T.SP.sm, T.SP.md, T.SP.sm))
        self._icon = QLabel()
        self._text = label(strip_icon(text), "body", wrap=True)
        lay.addWidget(self._icon, 0, Qt.AlignTop)
        lay.addWidget(self._text, 1)
        self.set_tone(tone)

    def set_text(self, text: str):
        # Şeridin kendi simgesi var; metnin başındaki ⚠/ℹ kopyası silinir.
        self._text.setText(strip_icon(text))

    def set_tone(self, tone: str):
        self._tone = tone
        p = T.palette()
        table = {"ok": (p.accent_tint, p.accent_line, p.accent, "success"),
                 "info": (p.surface_alt, p.line, p.info, "info"),
                 "warn": (p.surface_alt, p.line_strong, p.warn, "warning"),
                 "danger": (p.danger_tint, p.danger, p.danger, "error")}
        bg, ln, fg, ic = table.get(tone, table["info"])
        self.setStyleSheet(
            f"QFrame{{background:{bg};border:{max(1, T.px(1))}px solid {ln};"
            f"border-radius:{T.px(T.R.ctl)}px;}}")
        self._text.setStyleSheet(f"color:{p.ink}; border:0; background:transparent;")
        self._icon.setPixmap(icons.pixmap(ic, T.px(16), fg,
                                          self.devicePixelRatioF()))
        self._icon.setStyleSheet("border:0; background:transparent;")


# ---------------------------------------------------------------- alan/form
class Field(QWidget):
    """Etiketli denetim: etiket üstte, ipucu altta."""

    def __init__(self, text: str, widget: QWidget, hint: str = "",
                 parent=None):
        super().__init__(parent)
        lay = vbox(self, gap=T.SP.xs)
        self.label_widget = label(text, "label")
        lay.addWidget(self.label_widget)
        lay.addWidget(widget)
        self.input = widget
        self.hint_widget = None
        if hint:
            self.hint_widget = label(hint, "faint", wrap=True)
            lay.addWidget(self.hint_widget)


class FormGrid(QWidget):
    """Etiket | denetim çiftleri — etiketler hizalı tek kolonda."""

    def __init__(self, label_width: int = 150, parent=None):
        super().__init__(parent)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(T.px(T.SP.md))
        self.grid.setVerticalSpacing(T.px(T.SP.sm))
        self.grid.setColumnMinimumWidth(0, T.px(label_width))
        self.grid.setColumnStretch(1, 1)
        self._row = 0

    def add(self, text: str, widget: QWidget, hint: str = "") -> QWidget:
        lb = label(text, "body")
        lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.grid.addWidget(lb, self._row, 0)
        self.grid.addWidget(widget, self._row, 1)
        self._row += 1
        if hint:
            h = label(hint, "faint", wrap=True)
            self.grid.addWidget(h, self._row, 1)
            self._row += 1
        return widget

    def add_full(self, widget: QWidget):
        self.grid.addWidget(widget, self._row, 0, 1, 2)
        self._row += 1
        return widget


# ------------------------------------------------------------ bölüm başlığı
class SectionHeader(QWidget):
    """Sayfa içi bölüm başlığı — ad, sayaç ve eylemler."""

    def __init__(self, title: str, count: str = "", *,
                 actions: Sequence[QWidget] = (), parent=None):
        super().__init__(parent)
        lay = hbox(self, gap=T.SP.md)
        self.title_label = label(title, "subtitle")
        lay.addWidget(self.title_label)
        self.count_label = label(count, "faint")
        lay.addWidget(self.count_label)
        lay.addStretch(1)
        for a in actions:
            lay.addWidget(a)

    def set_count(self, text: str):
        self.count_label.setText(text)


# --------------------------------------------------------- bölümlü denetim
class Segmented(QWidget):
    """Birkaç seçenekten biri — yoğunluk, tema, kip için.

    Sekme değil: sayfa değiştirmez, bir AYARI değiştirir. Görsel olarak da
    sekmeden ayrı durur ki karışmasın.
    """

    changed = Signal(str)

    def __init__(self, options: Sequence[tuple[str, str]], value: str = "",
                 parent=None):
        super().__init__(parent)
        self._buttons: dict[str, QPushButton] = {}
        lay = hbox(self, gap=0)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        son = len(options) - 1
        for i, (key, text) in enumerate(options):
            b = QPushButton(strip_icon(text), self)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setProperty("seg", True)
            # Qt QSS `:first` / `:last` DESTEKLEMİYOR; uçları özellikle
            # işaretliyoruz, yoksa denetimin köşeleri kare kalıyor.
            b.setProperty("seg_pos", "only" if son == 0 else
                          "first" if i == 0 else
                          "last" if i == son else "mid")
            self._group.addButton(b)
            lay.addWidget(b)
            self._buttons[key] = b
            b.clicked.connect(lambda _c=False, k=key: self._pick(k))
        self.restyle()
        if value in self._buttons:
            self._buttons[value].setChecked(True)
        elif options:
            self._buttons[options[0][0]].setChecked(True)

    def _pick(self, key: str):
        self.changed.emit(key)

    def value(self) -> str:
        for k, b in self._buttons.items():
            if b.isChecked():
                return k
        return ""

    def set_value(self, key: str):
        if key in self._buttons:
            self._buttons[key].setChecked(True)

    def _fit(self):
        """Genişlik KALIN yazıya göre ölçülür.

        Seçili düğme yarı kalın çiziliyor ama düğme normal yazıyla
        ölçülüyordu; "Yalnız anahtarlar" seçilince metin kırpılıyordu.
        """
        fm = QFontMetrics(ui_font("body_em"))
        pad = 2 * T.px(T.SP.md) + T.px(4)
        for b in self._buttons.values():
            b.setMinimumWidth(fm.horizontalAdvance(b.text()) + pad)

    def restyle(self):
        p = T.palette()
        r = T.px(T.R.ctl)
        h = max(1, T.px(1))
        self.setStyleSheet(f"""
QPushButton[seg="true"] {{
    background:{p.surface}; color:{p.ink_2};
    border:{h}px solid {p.line_strong}; border-right-width:0;
    padding:0 {T.px(T.SP.md)}px; min-height:{T.px(28)}px;
    {T.font_css('body')}
}}
QPushButton[seg="true"][seg_pos="first"], QPushButton[seg="true"][seg_pos="only"] {{
    border-top-left-radius:{r}px; border-bottom-left-radius:{r}px;
}}
QPushButton[seg="true"][seg_pos="last"], QPushButton[seg="true"][seg_pos="only"] {{
    border-right-width:{h}px;
    border-top-right-radius:{r}px; border-bottom-right-radius:{r}px;
}}
QPushButton[seg="true"]:hover {{ background:{p.surface_hi}; color:{p.ink}; }}
QPushButton[seg="true"]:checked {{
    background:{p.accent_tint}; color:{p.accent};
    border-color:{p.accent_line};
    {T.font_css('body_em')}
}}
""")
        self._fit()


# -------------------------------------------------------------- yöntem kartı
class MethodCard(QFrame):
    """Seçilebilir yöntem kartı — radyo + başlık + açıklama + gövde.

    CMS sayfasındaki dört yöntem için. Yalnız SEÇİLİ olanın gövdesi açılır;
    bir zamanlar üçünün açıklaması aynı anda ekrandaydı ve 15 satır gri
    metin gerçek denetimlerle yarışıyordu.
    """

    picked = Signal(str)

    def __init__(self, key: str, title: str, hint: str, parent=None):
        super().__init__(parent)
        self.key = key
        self.setObjectName("SurfaceFlat")
        self.setCursor(Qt.PointingHandCursor)
        outer = vbox(self, gap=T.SP.sm,
                     margins=(T.SP.md, T.SP.md, T.SP.md, T.SP.md))

        top = QWidget(self)
        tl = hbox(top, gap=T.SP.sm)
        self.radio = QRadioButton(title, top)
        self.radio.setFont(ui_font("body_em"))
        self.radio.toggled.connect(self._toggled)
        tl.addWidget(self.radio, 1)
        outer.addWidget(top)

        self.hint_label = label(hint, "faint", wrap=True)
        self.hint_label.setContentsMargins(T.px(24), 0, 0, 0)
        outer.addWidget(self.hint_label)

        self.body_host = QWidget(self)
        self.body = vbox(self.body_host, gap=T.SP.md,
                         margins=(24, T.SP.sm, 0, 0))
        self.body_host.setVisible(False)
        outer.addWidget(self.body_host)

        self.restyle()

    def _toggled(self, on: bool):
        self.body_host.setVisible(on and self.body.count() > 0)
        self.restyle()
        if on:
            self.picked.emit(self.key)

    def mousePressEvent(self, e):
        self.radio.setChecked(True)
        super().mousePressEvent(e)

    def set_checked(self, on: bool):
        self.radio.setChecked(on)

    def is_checked(self) -> bool:
        return self.radio.isChecked()

    def restyle(self):
        p = T.palette()
        on = self.radio.isChecked()
        self.setStyleSheet(
            f"QFrame#SurfaceFlat{{background:{p.accent_tint if on else p.surface};"
            f"border:{max(1, T.px(1))}px solid "
            f"{p.accent_line if on else p.line};"
            f"border-radius:{T.px(T.R.card)}px;}}")


# ------------------------------------------------------------- adım şeridi
class StepRail(QWidget):
    """Sihirbaz adım göstergesi — tıklanabilir.

    Numaralar burada MEŞRU: içerik gerçekten bir sıra (bağlan → seç → taşı).
    """

    picked = Signal(int)

    def __init__(self, steps: Sequence[str], parent=None):
        super().__init__(parent)
        self._cells: list[tuple[QWidget, QLabel, QLabel, QLabel]] = []
        self._current = 1
        self._done: set[int] = set()
        lay = hbox(self, gap=T.SP.sm)
        for i, text in enumerate(steps, start=1):
            cell = QFrame(self)
            cell.setCursor(Qt.PointingHandCursor)
            cl = hbox(cell, gap=T.SP.sm,
                      margins=(T.SP.md, T.SP.sm, T.SP.md, T.SP.sm))
            num = QLabel(str(i), cell)
            num.setAlignment(Qt.AlignCenter)
            num.setFixedSize(T.px(22), T.px(22))
            cl.addWidget(num)
            texts = vbox(gap=0)
            name = label(text, "body_em")
            name.setMinimumWidth(0)
            state = label("", "faint")
            state.setMinimumWidth(0)
            texts.addWidget(name)
            texts.addWidget(state)
            cl.addLayout(texts, 1)
            lay.addWidget(cell, 1)
            cell.mousePressEvent = (lambda _e, k=i: self.picked.emit(k))
            self._cells.append((cell, num, name, state))
        self.restyle()

    def set_current(self, step: int):
        self._current = step
        self.restyle()

    def set_state(self, step: int, text: str, done: bool = False):
        """Adımın alt satırı. Uzun metin KISALTILIR.

        Tam metin ipucunda kalır: "Doğrudan göç — kaynaktan hedef CMS'e taşı
        (dosya üretilmez)" gibi bir cümle hücrenin asgari genişliğini
        çiviliyor ve sayfaya yatay kaydırma çubuğu ekliyordu.
        """
        if 1 <= step <= len(self._cells):
            kisa = text if len(text) <= 34 else text[:33].rstrip() + "…"
            self._cells[step - 1][3].setText(kisa)
            self._cells[step - 1][3].setToolTip(text if kisa != text else "")
            self._cells[step - 1][0].setToolTip(text)
            if done:
                self._done.add(step)
            else:
                self._done.discard(step)
            self.restyle()

    def restyle(self):
        p = T.palette()
        h = max(1, T.px(1))
        for i, (cell, num, name, state) in enumerate(self._cells, start=1):
            active = (i == self._current)
            done = i in self._done
            if active:
                bg, bd = p.accent_tint, p.accent_line
                nbg, nfg, nbd = p.accent, p.ink_on_accent, p.accent
                nfont = "body_em"
            elif done:
                bg, bd = p.surface, p.line
                nbg, nfg, nbd = p.accent_tint, p.accent, p.accent_line
                nfont = "body"
            else:
                bg, bd = p.surface, p.line
                nbg, nfg, nbd = p.surface_alt, p.ink_3, p.line_strong
                nfont = "body"
            cell.setStyleSheet(
                f"QFrame{{background:{bg};border:{h}px solid {bd};"
                f"border-radius:{T.px(T.R.card)}px;}}")
            num.setStyleSheet(
                f"background:{nbg};color:{nfg};border:{h}px solid {nbd};"
                f"border-radius:{T.px(11)}px;{T.font_css(nfont)}")
            name.setStyleSheet(
                f"color:{p.ink if (active or done) else p.ink_2};"
                "background:transparent;border:0;")
            state.setStyleSheet(
                f"color:{p.accent if done else p.ink_3};"
                "background:transparent;border:0;")


# ------------------------------------------------------------- boş durum
class EmptyState(QWidget):
    """Boş ekran bir davettir: ne olduğunu değil, NE YAPILACAĞINI söyler."""

    def __init__(self, icon_name: str, title: str, body: str = "",
                 action: QWidget | None = None, parent=None):
        super().__init__(parent)
        lay = vbox(self, gap=T.SP.md,
                   margins=(T.SP.xl, T.SP.xxl, T.SP.xl, T.SP.xxl))
        lay.setAlignment(Qt.AlignCenter)
        p = T.palette()
        ic = QLabel()
        ic.setPixmap(icons.pixmap(icon_name, T.px(40), p.ink_3,
                                  self.devicePixelRatioF(), 1.6))
        ic.setAlignment(Qt.AlignCenter)
        lay.addWidget(ic)
        tl = label(title, "subtitle")
        tl.setAlignment(Qt.AlignCenter)
        lay.addWidget(tl)
        self._body = None
        if body:
            # Ortalanan sarmalı bir etiket kendi sizeHint genişliğini alıyor,
            # o da TEK SATIRLIK; sonuç dar bir sütun ve alttan kesilen
            # metindi. Genişliği biz veriyoruz: okunabilir bir satır boyu
            # (≈60 karakter), ama ASLA kendi panelinden geniş değil — dar bir
            # bölmede sabit 380 piksel sağdan kırpılıyordu.
            bl = label(body, "faint", wrap=True)
            bl.setAlignment(Qt.AlignCenter)
            bl.setMinimumWidth(0)
            lay.addWidget(bl, 0, Qt.AlignHCenter)
            self._body = bl
        if action is not None:
            lay.addSpacing(T.px(T.SP.sm))
            lay.addWidget(action, 0, Qt.AlignHCenter)
        self._pad = T.px(T.SP.xl) * 2

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._body is not None:
            self._body.setFixedWidth(
                max(T.px(120), min(T.px(380), self.width() - self._pad)))


# -------------------------------------------------------- anahtar/değer ağacı
class KeyValueView(QTreeWidget):
    """Alan/değer ayrıntı panosu — gruplanabilir.

    Universe bilgisi, tablo ayrıntısı, ortam bilgisi gibi yerlerde geçiyor.
    """

    def __init__(self, key_header: str = "", value_header: str = "",
                 key_width: int = 190, parent=None):
        super().__init__(parent)
        self.setColumnCount(2)
        self.setHeaderLabels([key_header, value_header])
        self.setRootIsDecorated(True)
        self.setUniformRowHeights(True)
        self.setAlternatingRowColors(False)
        self.setSelectionMode(QTreeWidget.SingleSelection)
        self.setTextElideMode(Qt.ElideRight)
        self.setHorizontalScrollMode(QTreeWidget.ScrollPerPixel)
        self.setVerticalScrollMode(QTreeWidget.ScrollPerPixel)
        self.header().setStretchLastSection(True)
        self.setColumnWidth(0, T.px(key_width))
        self.setWordWrap(False)

    def group(self, text: str, open_: bool = True) -> QTreeWidgetItem:
        it = QTreeWidgetItem(self, [text, ""])
        f = ui_font("body_em")
        it.setFont(0, f)
        it.setForeground(0, QColor(T.palette().ink))
        it.setExpanded(open_)
        return it

    def pair(self, key: str, value, parent: QTreeWidgetItem | None = None,
             mono: bool = False) -> QTreeWidgetItem:
        txt = "—" if value in (None, "") else str(value)
        it = QTreeWidgetItem(parent or self, [key, txt])
        it.setForeground(0, QColor(T.palette().ink_2))
        if mono:
            it.setFont(1, ui_font("mono"))
        it.setToolTip(1, txt)
        return it

    def expand_all_items(self, on: bool = True):
        self.expandAll() if on else self.collapseAll()


# -------------------------------------------------------------------- toast
class Toast(QFrame):
    """Kısa bildirim — pencerenin sağ altında belirir, kendi söner."""

    def __init__(self, parent: QWidget, text: str, tone: str = "ok",
                 msec: int = 2600):
        super().__init__(parent)
        p = T.palette()
        col = {"ok": p.ok, "warn": p.warn, "danger": p.danger}.get(tone, p.accent)
        lay = hbox(self, gap=T.SP.sm,
                   margins=(T.SP.md, T.SP.sm, T.SP.md, T.SP.sm))
        ic = QLabel()
        ic.setPixmap(icons.pixmap(
            {"ok": "success", "warn": "warning", "danger": "error"}.get(tone, "info"),
            T.px(16), col, self.devicePixelRatioF()))
        lay.addWidget(ic)
        lb = label(text, "body")
        lb.setStyleSheet(f"color:{p.ink};background:transparent;border:0;")
        lay.addWidget(lb)
        self.setStyleSheet(
            f"QFrame{{background:{p.surface};"
            f"border:{max(1, T.px(1))}px solid {p.line_strong};"
            f"border-radius:{T.px(T.R.card)}px;}}")
        self.adjustSize()

        self._fx = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._fx)
        self._anim = QPropertyAnimation(self._fx, b"opacity", self)
        self._anim.setDuration(160)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

        self._place()
        self.show()
        self.raise_()
        self._anim.start()
        from PySide6.QtCore import QTimer
        QTimer.singleShot(msec, self._fade_out)

    def _place(self):
        par = self.parentWidget()
        if par is None:
            return
        m = T.px(T.SP.xl)
        self.move(par.width() - self.width() - m,
                  par.height() - self.height() - m)

    def _fade_out(self):
        self._anim.stop()
        self._anim.setStartValue(self._fx.opacity())
        self._anim.setEndValue(0.0)
        self._anim.finished.connect(self.deleteLater)
        self._anim.start()


# ----------------------------------------------------------------- sayfa
class CommandLayout(QLayout):
    """Komut düğmeleri düzeni — sığmazsa ALT SATIRA SARAR.

    NEDEN: dar bir pencerede (520 px ölçüldü) beş düğme yan yana sığmıyor ve
    QHBoxLayout onları birbirinin üstüne kırpıyordu; "Seçileni Dışa Aktar"
    düğmesi yarım görünüyordu. Sarma, düğme satırının HER ZAMAN tam
    okunabilir olmasını garanti eder — bu pencerelerin varlık sebebi.

    Tek satıra sığdığında `right=True` verilen düğmeler sağa yaslanır
    (birincil eylem sağda durur); sarma gerektiğinde hepsi soldan akar.
    """

    def __init__(self, parent=None, gap: int = T.SP.sm):
        super().__init__(parent)
        self._items: list = []
        self._right: list[bool] = []
        self.setSpacing(T.px(gap))

    # -- QLayout arayüzü ---------------------------------------------------
    def addItem(self, item):            # noqa: N802
        self._items.append(item)
        self._right.append(False)

    def add(self, w: QWidget, right: bool = False):
        self.addWidget(w)
        self._right[-1] = right
        return w

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, i: int):           # noqa: N802
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i: int):           # noqa: N802
        if 0 <= i < len(self._items):
            self._right.pop(i)
            return self._items.pop(i)
        return None

    def expandingDirections(self):      # noqa: N802
        return Qt.Orientations(0)

    def hasHeightForWidth(self) -> bool:    # noqa: N802
        return True

    def heightForWidth(self, w: int) -> int:    # noqa: N802
        return self._lay(QRect(0, 0, w, 0), test=True)

    def setGeometry(self, rect: QRect):     # noqa: N802
        super().setGeometry(rect)
        self._lay(rect, test=False)

    def sizeHint(self) -> QSize:        # noqa: N802
        m = self.contentsMargins()
        w = sum(it.sizeHint().width() for it in self._items)
        w += self.spacing() * max(0, len(self._items) - 1)
        h = max((it.sizeHint().height() for it in self._items), default=0)
        return QSize(w + m.left() + m.right(), h + m.top() + m.bottom())

    def minimumSize(self) -> QSize:     # noqa: N802
        m = self.contentsMargins()
        w = max((it.sizeHint().width() for it in self._items), default=0)
        h = max((it.sizeHint().height() for it in self._items), default=0)
        return QSize(w + m.left() + m.right(), h + m.top() + m.bottom())

    # -- yerleşim ----------------------------------------------------------
    def _lay(self, rect: QRect, test: bool) -> int:
        m = self.contentsMargins()
        area = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        sp = self.spacing()
        if not self._items:
            return m.top() + m.bottom()
        sizes = [it.sizeHint() for it in self._items]
        row_h = max(s.height() for s in sizes)
        total = sum(s.width() for s in sizes) + sp * (len(sizes) - 1)

        if total <= area.width():
            # Tek satır: sol grup soldan, sağ grup sağ kenara yaslı.
            x_left = area.x()
            right_w = sum(s.width() for s, r in zip(sizes, self._right) if r)
            n_right = sum(1 for r in self._right if r)
            x_right = area.right() + 1 - right_w - sp * max(0, n_right - 1)
            if not test:
                for it, s, is_right in zip(self._items, sizes, self._right):
                    if is_right:
                        it.setGeometry(QRect(x_right, area.y(),
                                             s.width(), row_h))
                        x_right += s.width() + sp
                    else:
                        it.setGeometry(QRect(x_left, area.y(),
                                             s.width(), row_h))
                        x_left += s.width() + sp
            return row_h + m.top() + m.bottom()

        # Sarma: hepsi soldan akar, satır dolunca alta iner.
        x, y, line_h = area.x(), area.y(), 0
        for it, s in zip(self._items, sizes):
            if x > area.x() and x + s.width() > area.right() + 1:
                x = area.x()
                y += line_h + sp
                line_h = 0
            if not test:
                it.setGeometry(QRect(x, y, s.width(), s.height()))
            x += s.width() + sp
            line_h = max(line_h, s.height())
        return y + line_h - rect.y() + m.bottom()


def relax_wrapped_labels(root: QWidget, min_w: int = 140) -> None:
    """Sarılan etiketlerin asgari genişliğini kırpar.

    QLabel sarma açıkken `minimumSizeHint()` olarak metnin doğal satır boyunu
    döndürebiliyor; bir düzende tek bir açıklama metni bütün pencerenin
    daralmasını engelliyor. Açık bir `minimumWidth`, ipucu yerine geçer.
    """
    px = T.px(min_w)
    for lb in root.findChildren(QLabel):
        if lb.wordWrap():
            lb.setMinimumWidth(px)


# ------------------------------------------------------- sayfa tabanı
class Page(QWidget):
    """Her sayfanın tabanı.

    İKİ YAPISAL GARANTİ — ikisi de canlıda yaşanmış hatalardan geliyor:

    1. GÖVDE HER ZAMAN KAYDIRILIR. İçerik ne kadar uzun olursa olsun, pencere
       ne kadar kısa olursa olsun kaydırma çubuğu çıkar. Eski Tk sürümünde
       kısa ekranlı bir BO sunucusu konsolunda "İndir" düğmesi pencerenin
       altında kalıyor ve kullanıcının yapabileceği hiçbir şey kalmıyordu.

    2. KOMUT ÇUBUĞU KAYDIRILMAZ. Düğmeler kaydırma alanının DIŞINDA, sabit
       bir satırda durur. Uzun süren bir işte "Durdur"un ekrandan çıkması
       kabul edilemez.

    Alt sınıf `self.body` düzenine içerik, `self.commands` düzenine düğme
    koyar. `scroll=False` verilirse gövde kaydırılmaz — tam ekranı dolduran
    tek bir tablo/tuval için (onların kendi kaydırması vardır).
    """

    def __init__(self, title: str = "", subtitle: str = "", *,
                 scroll: bool = True, pad: int = T.SP.xl, parent=None):
        super().__init__(parent)
        self._scrolls = scroll
        self._cmd_right = False
        root = vbox(self, gap=0)

        # --- başlık satırı ---------------------------------------------
        self.header = QWidget(self)
        hl = hbox(self.header, gap=T.SP.md,
                  margins=(pad, T.SP.lg, pad, T.SP.md))
        texts = vbox(gap=2)
        self.title_label = label(title, "title")
        texts.addWidget(self.title_label)
        self.subtitle_label = label(subtitle, "faint", wrap=True)
        self.subtitle_label.setVisible(bool(subtitle))
        texts.addWidget(self.subtitle_label)
        hl.addLayout(texts, 1)
        self.header_actions = hbox(gap=T.SP.sm)
        hl.addLayout(self.header_actions)
        self.metric_label = label("", "metric")
        hl.addWidget(self.metric_label, 0, Qt.AlignVCenter)
        root.addWidget(self.header)
        self._hair = hair()
        root.addWidget(self._hair)

        # --- gövde -------------------------------------------------------
        if scroll:
            self.area = QScrollArea(self)
            self.area.setWidgetResizable(True)
            self.area.setFrameShape(QFrame.NoFrame)
            self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            self.area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            # QSS kuralı `QFrame#Canvas`; düz bir QWidget'e zemin rengi hiç
            # uygulanmıyordu (sayfa pencere dışında gösterilince görülüyor).
            inner = QFrame()
            inner.setFrameShape(QFrame.NoFrame)
            inner.setObjectName("Canvas")
            self.body = vbox(inner, gap=T.SP.lg,
                             margins=(pad, T.SP.lg, pad, T.SP.xl))
            self.area.setWidget(inner)
            root.addWidget(self.area, 1)
            self._inner = inner
        else:
            host = QWidget(self)
            self.body = vbox(host, gap=T.SP.md,
                             margins=(pad, T.SP.md, pad, T.SP.md))
            root.addWidget(host, 1)
            self.area = None
            self._inner = host

        # --- komut çubuğu (sabit) -----------------------------------------
        self.command_bar = QWidget(self)
        self.command_bar.setObjectName("Rail")
        # SARAN düzen: dar bir pencerede yan yana sığmayan düğmeler
        # birbirinin üstüne binip okunmaz oluyordu. Artık alt satıra iner.
        cl = CommandLayout(self.command_bar, gap=T.SP.sm)
        cl.setContentsMargins(T.px(pad), T.px(T.SP.sm),
                              T.px(pad), T.px(T.SP.sm))
        self.commands = cl
        self.command_bar.setVisible(False)
        self._cmd_hair = hair()
        self._cmd_hair.setVisible(False)
        root.addWidget(self._cmd_hair)
        root.addWidget(self.command_bar)

    # -- başlık -----------------------------------------------------------
    def set_title(self, text: str):
        self.title_label.setText(text)

    def set_subtitle(self, text: str):
        self.subtitle_label.setText(text)
        self.subtitle_label.setVisible(bool(text))

    def set_metric(self, text: str):
        """Sayfanın tek önemli sayısı — başlığın sağ ucunda."""
        self.metric_label.setText(text)

    def add_header_action(self, w: QWidget):
        self.header_actions.addWidget(w)
        return w

    # -- komutlar ----------------------------------------------------------
    def add_command(self, w: QWidget, right: bool = False):
        """Komut çubuğuna düğme ekler. `right=True` sağ uca yaslar."""
        self.commands.add(w, right or self._cmd_right)
        self.command_bar.setVisible(True)
        self._cmd_hair.setVisible(True)
        return w

    def command_stretch(self):
        """Bundan sonra eklenenler SAĞ uçta toplanır.

        Eski `addStretch` karşılığı: saran düzende boşluk esnetmek yerine
        düğmeyi 'sağ grup'a yazıyoruz; sarma gerektiğinde hepsi soldan akar.
        """
        self._cmd_right = True

    # -- gövde -------------------------------------------------------------
    def add(self, *widgets: QWidget):
        for w in widgets:
            self.body.addWidget(w)
        return self

    def add_stretch(self):
        self.body.addStretch(1)

    def restyle(self):
        """Tema/ölçek değişince alt sınıflar bunu genişletir.

        Sınıf listesi tutmak yerine `restyle` metodu OLAN her alt denetim
        çağrılır: yeni bir bileşen eklendiğinde burayı güncellemek unutulmaz.
        """
        for w in self.findChildren(QWidget):
            fn = getattr(w, "restyle", None)
            if callable(fn) and w is not self:
                fn()
