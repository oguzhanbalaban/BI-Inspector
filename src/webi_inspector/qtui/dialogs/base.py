"""Diyalog tabanı — dört pencerenin paylaştığı iskelet.

NEDEN AYRI BİR TABAN:
    Dört diyalogun dördü de aynı yapısal garantiyi vermek zorunda. Garantiyi
    dört kez yazmak, üçünde unutmak demektir; canlıda tam olarak bu oldu.

İKİ YAPISAL GARANTİ — ikisi de yaşanmış hatalardan geliyor (bkz. widgets.Page):

1. GÖVDE HER ZAMAN KAYDIRILIR. Pencere ne kadar kısalırsa kısalsın içerik
   kaybolmaz; kaydırma çubuğu çıkar.

2. KOMUT ÇUBUĞU KAYDIRILMAZ. Düğmeler kaydırma alanının DIŞINDA sabit bir
   satırda durur. Kullanıcının en sert şikâyeti buydu: kısa ekranlı bir BO
   sunucusu konsolunda "Kaydet" düğmesi pencerenin altında kalıyor ve
   yapılabilecek hiçbir şey kalmıyordu. Artık düğme satırına ulaşılamaması
   yapısal olarak imkânsız.

Pencere boyu `setSizeGripEnabled` + küçük bir alt sınır ile serbesttir;
tasarım 520x380'e kadar sıkışır ve orada hâlâ kullanılabilir.
"""

from __future__ import annotations

from typing import Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog, QFrame, QLabel, QLineEdit, QMessageBox, QScrollArea,
    QSizePolicy, QSplitter, QWidget,
)

from .. import icons
from .. import tokens as T
from .. import widgets as W
from ...ui.i18n import t


# --------------------------------------------------------------- ileti kutuları
def _box(parent, kind: str, text: str, title: str = "") -> QMessageBox:
    """Tema ile uyumlu ileti kutusu.

    Qt'nin kendi simgeleri sistem temasından gelir ve koyu temada parlak
    beyaz bir daire gibi durur; kendi simge setimizi koyuyoruz.
    """
    p = T.palette()
    mb = QMessageBox(parent)
    mb.setWindowTitle(title or t("app.title"))
    mb.setText(text)
    mb.setTextInteractionFlags(Qt.TextSelectableByMouse)
    tone = {"info": (p.info, "info"), "warn": (p.warn, "warning"),
            "error": (p.danger, "error"), "ask": (p.accent, "info")}
    col, name = tone.get(kind, tone["info"])
    mb.setIcon(QMessageBox.NoIcon)
    mb.setIconPixmap(icons.pixmap(name, T.px(32), col,
                                 mb.devicePixelRatioF(), 1.8))
    return mb


def info(parent, text: str, title: str = "") -> None:
    mb = _box(parent, "info", text, title)
    mb.setStandardButtons(QMessageBox.Ok)
    mb.button(QMessageBox.Ok).setText(t("common.close"))
    mb.exec()


def error(parent, text: str, title: str = "") -> None:
    mb = _box(parent, "error", text, title)
    mb.setStandardButtons(QMessageBox.Ok)
    mb.button(QMessageBox.Ok).setText(t("common.close"))
    mb.exec()


def ask(parent, text: str, title: str = "", danger: bool = False) -> bool:
    """Evet/Hayır sorusu. Varsayılan HAYIR — yıkıcı işte kazara Enter olmasın."""
    mb = _box(parent, "warn" if danger else "ask", text, title)
    mb.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
    yes, no = mb.button(QMessageBox.Yes), mb.button(QMessageBox.No)
    yes.setText(t("common.yes"))
    no.setText(t("common.no"))
    if danger:
        yes.setProperty("kind", "danger")
    mb.setDefaultButton(QMessageBox.No)
    return mb.exec() == QMessageBox.Yes


# ----------------------------------------------------------------- yardımcı
def path_field(text: str = "", parent=None) -> QLineEdit:
    """Yol gösterimi — salt okunur kutu, QLabel DEĞİL.

    NEDEN: sarılmayan bir QLabel'ın asgari genişliği METNİN TAMAMI kadardır;
    uzun bir yol (ölçüldü: 1872 px) pencerenin asgari genişliğini kendi
    boyuna çeker ve kaydırma alanı yatay çubuk göstermeye başlar — satırın
    sağındaki düğmeler ekrandan çıkar. Salt okunur kutu daralabilir, içinde
    kaydırır, metni seçilip kopyalanabilir kalır.
    """
    e = QLineEdit(text, parent)
    e.setObjectName("Mono")
    e.setReadOnly(True)
    e.setCursorPosition(0)
    e.setMinimumWidth(T.px(120))
    return e


# Sarmalayan komut düzeni ve etiket gevşetmesi artık ORTAK temelde:
# sayfalar da aynı sorunu yaşıyordu, iki kopya tutmanın anlamı yok.
CommandLayout = W.CommandLayout
relax_wrapped_labels = W.relax_wrapped_labels


# ------------------------------------------------------------------- iskelet
class Sheet(QDialog):
    """Başlık + kaydırılan gövde + sabit komut çubuğu.

    Alt sınıf `self.body` düzenine içerik, `self.add_command()` ile düğme
    koyar. `scroll=False` yalnız tek bir tablonun tüm alanı doldurduğu
    (kendi kaydırması olan) durumlar için.
    """

    def __init__(self, parent=None, *, title: str = "", subtitle: str = "",
                 icon_name: str = "", scroll: bool = True, pad: int = T.SP.lg,
                 size: tuple[int, int] = (860, 620),
                 actions: Sequence[QWidget] = ()):
        super().__init__(parent)
        self._cmd_right = False
        self.setWindowTitle(title or t("app.title"))
        self.setSizeGripEnabled(True)
        # Alt sınır bilerek küçük: 520x380 bir "tasarım dışı" boy değil,
        # desteklenen en küçük boy. Orada da düğmeler görünür, gövde kaydırılır.
        self.setMinimumSize(T.px(380), T.px(260))
        self.resize(T.px(size[0]), T.px(size[1]))

        root = W.vbox(self, gap=0)

        # --- başlık (kaydırılmaz) ----------------------------------------
        self.header = QWidget(self)
        hl = W.hbox(self.header, gap=T.SP.md,
                    margins=(pad, T.SP.lg, pad, T.SP.md))
        if icon_name:
            mark = QLabel(self.header)
            mark.setPixmap(icons.pixmap(icon_name, T.px(22), T.palette().accent,
                                        self.devicePixelRatioF(), 1.8))
            mark.setFixedWidth(T.px(30))
            hl.addWidget(mark, 0, Qt.AlignTop)
        texts = W.vbox(gap=2)
        self.title_label = W.label(title, "title")
        texts.addWidget(self.title_label)
        self.subtitle_label = W.label(subtitle, "faint", wrap=True)
        self.subtitle_label.setVisible(bool(subtitle))
        texts.addWidget(self.subtitle_label)
        hl.addLayout(texts, 1)
        self.header_actions = W.hbox(gap=T.SP.sm)
        hl.addLayout(self.header_actions)
        self.metric_label = W.label("", "metric")
        hl.addWidget(self.metric_label, 0, Qt.AlignVCenter)
        for a in actions:
            self.header_actions.addWidget(a)
        root.addWidget(self.header)
        root.addWidget(W.hair())

        # --- orta alan ----------------------------------------------------
        # `middle` ayrı bir düzen: alt sınıf gövdenin ALTINA (kaydırma alanının
        # dışına) bir pano ekleyebilsin diye — ör. iş kaydı.
        self.middle = W.vbox(gap=0)
        root.addLayout(self.middle, 1)

        self._scrolls = scroll
        if scroll:
            self.area = QScrollArea(self)
            self.area.setWidgetResizable(True)
            self.area.setFrameShape(QFrame.NoFrame)
            self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            self.area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            # Kaydırma alanının kendi alt sınırı küçük kalmalı; yoksa içerideki
            # uzun form pencerenin küçülmesini engeller ve kaydırma anlamsızlaşır.
            self.area.setMinimumHeight(T.px(60))
            self.area.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            inner = QFrame()
            inner.setObjectName("Canvas")
            self.body = W.vbox(inner, gap=T.SP.lg,
                               margins=(pad, T.SP.lg, pad, T.SP.xl))
            self.area.setWidget(inner)
            self._inner = inner
            self.middle.addWidget(self.area, 1)
        else:
            host = QFrame(self)
            host.setObjectName("Canvas")
            self.body = W.vbox(host, gap=T.SP.md,
                               margins=(pad, T.SP.md, pad, T.SP.md))
            self.area = None
            self._inner = host
            self.middle.addWidget(host, 1)

        # --- komut çubuğu (sabit, her zaman erişilebilir) ------------------
        self._cmd_hair = W.hair()
        root.addWidget(self._cmd_hair)
        self.command_bar = QFrame(self)
        self.command_bar.setObjectName("Rail")
        self.commands = CommandLayout(self.command_bar)
        self.commands.setContentsMargins(T.px(pad), T.px(T.SP.sm),
                                         T.px(pad), T.px(T.SP.sm))
        # Yükseklik genişliğe bağlı: dar pencerede düğmeler sararken çubuk
        # kendiliğinden ikinci satıra büyüsün.
        sp = self.command_bar.sizePolicy()
        sp.setHeightForWidth(True)
        self.command_bar.setSizePolicy(sp)
        root.addWidget(self.command_bar)

        # Esc her zaman kapatır (QDialog varsayılanı), Ctrl+W de kapatsın.
        QShortcut(QKeySequence("Ctrl+W"), self, self.reject)

    # -- başlık -----------------------------------------------------------
    def set_subtitle(self, text: str):
        self.subtitle_label.setText(text)
        self.subtitle_label.setVisible(bool(text))

    def set_metric(self, text: str):
        """Pencerenin tek önemli sayısı — başlığın sağ ucunda."""
        self.metric_label.setText(text)

    def add_header_action(self, w: QWidget) -> QWidget:
        self.header_actions.addWidget(w)
        return w

    # -- gövde -------------------------------------------------------------
    def add(self, *widgets: QWidget):
        for w in widgets:
            self.body.addWidget(w)
        return self

    def add_layout(self, lay, stretch: int = 0):
        self.body.addLayout(lay, stretch)
        return self

    def add_stretch(self):
        self.body.addStretch(1)

    def add_split(self, widget: QWidget, top: int = 520, bottom: int = 190
                  ) -> QSplitter:
        """Kaydırılan gövdeyi ve `widget`'ı sürüklenebilir bir ayraçla böler.

        Kayıt panosu gibi "gövdeyle yarışan" panolar için: kullanıcı hangisine
        ne kadar yer vereceğine kendi karar verir. Komut çubuğu bölmenin
        dışında kaldığı için garanti bozulmaz.

        `top`/`bottom` mantıksal piksel: başlangıç payları. Oran değil mutlak
        değer veriyoruz; esneme katsayısı bırakılınca form, kayıt panosuna
        yer açmak için gereğinden çok daralıyordu.
        """
        host = self.area if self._scrolls else self._inner
        self.middle.removeWidget(host)
        split = QSplitter(Qt.Vertical, self)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(T.px(9))
        split.addWidget(host)
        split.addWidget(widget)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        split.setSizes([T.px(top), T.px(bottom)])
        self.middle.addWidget(split, 1)
        self._split = split
        return split

    # -- komutlar ----------------------------------------------------------
    def add_command(self, w: QWidget, right: bool = False) -> QWidget:
        """Komut çubuğuna düğme ekler. `right=True` sağ gruba koyar."""
        self.commands.add(w, right or self._cmd_right)
        return w

    def command_stretch(self):
        """Bundan sonra eklenen düğmeler sağ gruba gider."""
        self._cmd_right = True

    # -- yerleşim ----------------------------------------------------------
    def showEvent(self, event):
        """İlk gösterimde sarılan etiketlerin asgari genişliğini kırp.

        Alt sınıfın kurduğu her şey artık yerinde; tek bir geçiş yeter.
        """
        if not getattr(self, "_relaxed", False):
            self._relaxed = True
            relax_wrapped_labels(self)
        super().showEvent(event)

    # -- bildirim ----------------------------------------------------------
    def toast(self, text: str, tone: str = "ok"):
        W.Toast(self, text, tone)

    def ask(self, text: str, danger: bool = False) -> bool:
        return ask(self, text, self.windowTitle(), danger)

    def info(self, text: str):
        info(self, text, self.windowTitle())

    def error(self, text: str):
        error(self, text, self.windowTitle())

    # -- tema --------------------------------------------------------------
    def restyle(self):
        for w in self.findChildren((W.Badge, W.Banner, W.Segmented)):
            w.restyle()
