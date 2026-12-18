"""Notlar / uyarılar sayfası.

Çözümleme sırasında atlanan dosyalar, şifreli universe'ler, okunamayan
sorgular burada toplanır. Eskiden tek bir düz metin kutusuydu; aranabilir
ve kopyalanabilir olması gerekiyordu, çünkü bu liste müşteriye rapor
edilen şey.
"""

from __future__ import annotations

from PySide6.QtWidgets import QLineEdit, QPlainTextEdit, QSizePolicy

from .. import tokens as T
from .. import widgets as W
from ..style import mono_font
from ...ui.i18n import t


class NotesPage(W.Page):
    def __init__(self, parent=None):
        super().__init__(t("page.notes"), parent=parent, scroll=False)
        self.result = None
        self._lines: list[str] = []

        bar = W.hbox(gap=T.SP.sm)
        self.search = QLineEdit(self)
        self.search.setPlaceholderText(t("common.search"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _s: self._render())
        bar.addWidget(self.search, 1)
        bar.addWidget(W.button(t("log.copy"), "", "copy", self._copy))
        self.body.addLayout(bar)

        self.view = QPlainTextEdit(self)
        self.view.setReadOnly(True)
        self.view.setObjectName("Mono")
        self.view.setFont(mono_font())
        self.view.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.add(self.view)
        self.body.setStretchFactor(self.view, 1)

        self.empty = W.EmptyState("note", t("notes.empty"), "")
        self.add(self.empty)

    def set_result(self, result):
        self.result = result
        self._lines = list(getattr(result, "notes", None) or [])
        self._render()

    def _render(self):
        term = (self.search.text() or "").strip().lower()
        lines = [n for n in self._lines if not term or term in n.lower()]
        has = bool(lines)
        self.view.setVisible(has)
        self.empty.setVisible(not has)
        self.view.setPlainText("\n\n".join(lines))
        self.set_metric(str(len(self._lines)) if self._lines else "")
        if term and self._lines:
            self.set_subtitle(f"{len(lines)} / {len(self._lines)}")
        else:
            self.set_subtitle("")

    def _copy(self):
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(self.view.toPlainText())
        W.Toast(self.window(), t("log.copy"))
