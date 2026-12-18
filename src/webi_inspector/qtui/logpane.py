"""İş kaydı panosu — uzun süren işlerin canlı çıktısı.

NEDEN BÜYÜK:
    Kullanıcının en sert eleştirisi buydu: "log sekmeleri en altta çük kadar
    bir kısımda gösteriliyor, böyle tasarım olmaz." Haklıydı. Bu pano artık
    bulunduğu alanı doldurur ve sayfanın ana parçasıdır; ayarlar onun
    üstünde, sürüklenebilir bir ayraçla durur.

NEDEN EŞARALIK YAZI:
    İçerik gerçekten makine çıktısı — lcm_cli satırları, nesne kimlikleri,
    yollar. Hizalanmış sütunlar okunurluğu artırır. Burada eşaralık yazı bir
    süsleme değil, bilgidir.
"""

from __future__ import annotations

import os
import re
import time
from typing import Iterable

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QColor, QSyntaxHighlighter, QTextCharFormat, QTextCursor, QTextOption,
)
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QLineEdit, QPlainTextEdit, QSizePolicy,
    QTabWidget,
)

from . import tokens as T
from . import widgets as W
from .style import mono_font
from ..ui.i18n import t

# Satır sınıflandırması — lcm_cli ve kendi iletilerimizin ortak kalıpları.
_RE_ERROR = re.compile(
    r"\b(hata|error|failed|failure|exception|cannot|denied|FWM \d|FWB \d"
    r"|LCM\w*\d{4}E)\b", re.I)
_RE_WARN = re.compile(r"\b(uyar[ıi]|warn(ing)?|skipped|atland[ıi]|partial)\b", re.I)
_RE_OK = re.compile(
    r"\b(tamam|ba[şs]ar[ıi]l[ıi]|success(fully)?|completed|overwritten|done"
    r"|no errors detected)\b", re.I)
_RE_STEP = re.compile(r"^\s*\[\d+\s*/\s*\d+\]")


class _Highlighter(QSyntaxHighlighter):
    """Satır düzeyinde renklendirme — hata kırmızı, başarı yeşil, adım vurgu."""

    def __init__(self, doc):
        super().__init__(doc)
        self.rebuild()

    def rebuild(self):
        p = T.palette()
        self.f_err = QTextCharFormat()
        self.f_err.setForeground(QColor(p.danger))
        self.f_warn = QTextCharFormat()
        self.f_warn.setForeground(QColor(p.warn))
        self.f_ok = QTextCharFormat()
        self.f_ok.setForeground(QColor(p.ok))
        self.f_step = QTextCharFormat()
        self.f_step.setForeground(QColor(p.accent))
        self.f_time = QTextCharFormat()
        self.f_time.setForeground(QColor(p.ink_3))
        self.rehighlight()

    def highlightBlock(self, text: str):
        if not text:
            return
        # Zaman damgası her zaman soluk — göz satırın içeriğine gitsin.
        m = re.match(r"^\s*\d{2}:\d{2}:\d{2}", text)
        if m:
            self.setFormat(0, m.end(), self.f_time)
        start = m.end() if m else 0
        rest = text[start:]
        if _RE_ERROR.search(rest):
            self.setFormat(start, len(rest), self.f_err)
        elif _RE_WARN.search(rest):
            self.setFormat(start, len(rest), self.f_warn)
        elif _RE_OK.search(rest):
            self.setFormat(start, len(rest), self.f_ok)
        elif _RE_STEP.match(rest):
            self.setFormat(start, len(rest), self.f_step)


class LogView(QPlainTextEdit):
    """Tek bir kayıt akışı."""

    MAX_LINES = 60000

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setObjectName("Mono")
        self.setFont(mono_font())
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setMaximumBlockCount(self.MAX_LINES)
        self.setWordWrapMode(QTextOption.NoWrap)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._follow = True
        self.verticalScrollBar().valueChanged.connect(self._track_follow)
        self.hl = _Highlighter(self.document())

    def _track_follow(self, _v=None):
        sb = self.verticalScrollBar()
        self._follow = sb.value() >= sb.maximum() - 2

    def append_line(self, text: str, stamp: bool = True):
        line = (time.strftime("%H:%M:%S  ") if stamp else "") + str(text)
        self.appendPlainText(line)
        if self._follow:
            self.moveCursor(QTextCursor.End)
            self.ensureCursorVisible()

    def set_wrap(self, on: bool):
        self.setLineWrapMode(QPlainTextEdit.WidgetWidth if on
                             else QPlainTextEdit.NoWrap)
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere if on
                             else QTextOption.NoWrap)

    def follow_end(self):
        self._follow = True
        self.moveCursor(QTextCursor.End)
        self.ensureCursorVisible()


class LogPane(QFrame):
    """Başlık + araçlar + bir ya da birkaç kayıt sekmesi.

    Tek akış için `LogPane()`; birkaçı için `LogPane(tabs=[(key, title), ...])`.
    """

    def __init__(self, title: str = "", tabs: Iterable[tuple[str, str]] = (),
                 parent=None):
        super().__init__(parent)
        self.setObjectName("Surface")
        lay = W.vbox(self, gap=T.SP.sm,
                     margins=(T.SP.md, T.SP.sm, T.SP.md, T.SP.md))

        bar = W.hbox(gap=T.SP.xs)
        self.title_label = W.label(title or t("cms.joblog"), "subtitle")
        bar.addWidget(self.title_label)
        self.count_label = W.label("", "faint")
        bar.addWidget(self.count_label)
        bar.addStretch(1)

        self.find_box = QLineEdit()
        self.find_box.setPlaceholderText(t("log.find"))
        self.find_box.setClearButtonEnabled(True)
        self.find_box.setFixedWidth(T.px(190))
        self.find_box.textChanged.connect(self._find)
        bar.addWidget(self.find_box)

        self.btn_wrap = W.icon_button("wrap", t("cms.log_wrap"),
                                      self._toggle_wrap, checkable=True)
        self.btn_follow = W.icon_button("caret_down", t("log.follow"),
                                        self._follow_now)
        self.btn_copy = W.icon_button("copy", t("log.copy"), self.copy_all)
        self.btn_save = W.icon_button("save", t("cms.log_save"), self.save_as)
        self.btn_clear = W.icon_button("trash", t("log.clear"), self.clear)
        for b in (self.btn_wrap, self.btn_follow, self.btn_copy,
                  self.btn_save, self.btn_clear):
            bar.addWidget(b)
        lay.addLayout(bar)

        self._views: dict[str, LogView] = {}
        self.tabs: QTabWidget | None = None
        tabs = list(tabs)
        if tabs:
            self.tabs = QTabWidget(self)
            for key, label_ in tabs:
                v = LogView(self)
                self._views[key] = v
                self.tabs.addTab(v, label_)
            lay.addWidget(self.tabs, 1)
        else:
            v = LogView(self)
            self._views["main"] = v
            lay.addWidget(v, 1)

        # Panonun kendisi esnesin — sayfanın ana parçası bu.
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumHeight(T.px(190))

    # -- erişim ------------------------------------------------------------
    def view(self, key: str = "main") -> LogView:
        return self._views.get(key) or next(iter(self._views.values()))

    def current(self) -> LogView:
        if self.tabs is not None:
            w = self.tabs.currentWidget()
            if isinstance(w, LogView):
                return w
        return self.view()

    # -- yazma -------------------------------------------------------------
    def write(self, text: str, key: str = "main", stamp: bool = True):
        self.view(key).append_line(text, stamp)
        self._refresh_count()

    def write_many(self, lines: Iterable[str], key: str = "main"):
        v = self.view(key)
        for ln in lines:
            v.append_line(ln)
        self._refresh_count()

    def clear(self, key: str | None = None):
        (self.current() if key is None else self.view(key)).clear()
        self._refresh_count()

    def text(self, key: str | None = None) -> str:
        return (self.current() if key is None else self.view(key)).toPlainText()

    def is_empty(self) -> bool:
        return not self.text().strip()

    def _refresh_count(self):
        n = self.current().blockCount()
        self.count_label.setText(f"{n} {t('log.lines')}" if n > 1 else "")

    # -- araçlar -----------------------------------------------------------
    def _toggle_wrap(self):
        on = self.btn_wrap.isChecked()
        for v in self._views.values():
            v.set_wrap(on)

    def _follow_now(self):
        self.current().follow_end()

    def copy_all(self):
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(self.text())

    def _find(self, term: str):
        """Arama — eşleşmeleri vurgular, ilkine gider."""
        v = self.current()
        v.setExtraSelections([])
        if not term:
            return
        p = T.palette()
        sels = []
        fmt = QTextCharFormat()
        fmt.setBackground(QColor(p.accent_tint))
        fmt.setForeground(QColor(p.accent))
        doc = v.document()
        cur = QTextCursor(doc)
        first = None
        while True:
            cur = doc.find(term, cur, doc.FindFlag(0))
            if cur.isNull():
                break
            sel = QPlainTextEdit.ExtraSelection()
            sel.cursor, sel.format = cur, fmt
            sels.append(sel)
            if first is None:
                first = QTextCursor(cur)
            if len(sels) > 2000:
                break
        v.setExtraSelections(sels)
        if first is not None:
            v.setTextCursor(first)
            v.ensureCursorVisible()

    def save_as(self, path: str = ""):
        if self.is_empty():
            W.Toast(self.window(), t("cms.log_empty"), "warn")
            return ""
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self, t("cms.log_save"),
                "is-kaydi-" + time.strftime("%Y%m%d-%H%M%S") + ".log",
                "Log (*.log);;" + t("dlg.all_files") + " (*.*)")
        if not path:
            return ""
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.text())
        W.Toast(self.window(), t("cms.log_saved") + " " + os.path.basename(path))
        return path

    def restyle(self):
        for v in self._views.values():
            v.hl.rebuild()
