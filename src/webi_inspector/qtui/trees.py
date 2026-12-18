"""Ağaç görünümleri — rapor ağacı, universe ağacı, onay kutulu klasör ağacı."""

from __future__ import annotations

from typing import Iterable, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QMenu, QTreeWidget,
    QTreeWidgetItem, QTreeWidgetItemIterator,
)

from . import tokens as T
from .style import ui_font
from ..ui.i18n import t

ROLE_PAYLOAD = Qt.UserRole + 1
ROLE_SORT = Qt.UserRole + 2


class BaseTree(QTreeWidget):
    """Ortak davranış: tema, satır yüksekliği, arama, aç/kapat, kopyala."""

    def __init__(self, headers: Sequence[str], widths: Sequence[int] = (),
                 parent=None):
        super().__init__(parent)
        self.setColumnCount(len(headers))
        self.setHeaderLabels(list(headers))
        self.setUniformRowHeights(True)
        self.setAlternatingRowColors(False)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setTextElideMode(Qt.ElideRight)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setExpandsOnDoubleClick(True)
        hh = self.header()
        hh.setHighlightSections(False)
        hh.setStretchLastSection(True)
        for i, w in enumerate(widths):
            if i < len(headers):
                self.setColumnWidth(i, T.px(w))
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)

    # -- biçim -------------------------------------------------------------
    def mark_group(self, item: QTreeWidgetItem, column: int = 0):
        item.setFont(column, ui_font("body_em"))

    def mark_tone(self, item: QTreeWidgetItem, tone: str, column: int = 0):
        p = T.palette()
        col = {"accent": p.accent, "ok": p.ok, "warn": p.warn,
               "danger": p.danger, "muted": p.ink_3,
               "measure": p.measure_fg}.get(tone)
        if col:
            item.setForeground(column, QBrush(QColor(col)))

    # -- gezinme -----------------------------------------------------------
    def expand_all_items(self, on: bool = True):
        self.expandAll() if on else self.collapseAll()

    def find_text(self, term: str) -> int:
        """Eşleşen ilk düğüme gider; eşleşme sayısını döndürür."""
        term = (term or "").strip().lower()
        if not term:
            self.clearSelection()
            return 0
        hits = []
        it = QTreeWidgetItemIterator(self)
        while it.value():
            node = it.value()
            if any(term in (node.text(c) or "").lower()
                   for c in range(self.columnCount())):
                hits.append(node)
            it += 1
        if hits:
            self.setCurrentItem(hits[0])
            self.scrollToItem(hits[0])
        return len(hits)

    # -- kopyala -----------------------------------------------------------
    def copy_subtree(self, root: QTreeWidgetItem | None = None) -> str:
        lines: list[str] = []

        def walk(node: QTreeWidgetItem, depth: int):
            cells = [node.text(c) for c in range(self.columnCount())]
            lines.append("    " * depth + "\t".join(x for x in cells if x))
            for i in range(node.childCount()):
                walk(node.child(i), depth + 1)

        if root is not None:
            walk(root, 0)
        else:
            for i in range(self.topLevelItemCount()):
                walk(self.topLevelItem(i), 0)
        text = "\n".join(lines)
        QApplication.clipboard().setText(text)
        return text

    def _menu(self, pos):
        m = QMenu(self)
        node = self.itemAt(pos)
        if node is not None:
            m.addAction(t("common.copy"), lambda: self.copy_subtree(node))
        m.addAction(t("table.copy_all"), lambda: self.copy_subtree(None))
        m.addSeparator()
        m.addAction(t("common.expand"), self.expandAll)
        m.addAction(t("common.collapse"), self.collapseAll)
        m.exec(self.viewport().mapToGlobal(pos))

    def refresh_metrics(self):
        self.setStyleSheet("")      # QSS'in satır yüksekliğini yeniden alsın



class CheckTree(BaseTree):
    """Üç durumlu onay kutulu ağaç — CMS klasör seçimi için.

    Bir klasör işaretlenince ALTINDAKİLER de işaretlenir; bir çocuk
    kaldırılınca üst klasör "kısmen" duruma düşer. Eski arayüzde bu
    "☐/☑" metin oyunuyla yapılıyordu ve tıklama alanı belirsizdi; Qt'nin
    gerçek onay kutusu hem erişilebilir hem klavyeyle kullanılabilir.
    """

    checked_changed = Signal(int)

    def __init__(self, headers: Sequence[str], widths: Sequence[int] = (),
                 parent=None):
        super().__init__(headers, widths, parent)
        self._guard = False
        self.itemChanged.connect(self._on_changed)

    def add_node(self, parent: QTreeWidgetItem | None, texts: Sequence[str],
                 payload=None, checked: bool = False) -> QTreeWidgetItem:
        node = QTreeWidgetItem(parent or self, list(texts))
        node.setFlags(node.flags() | Qt.ItemIsUserCheckable
                      | Qt.ItemIsAutoTristate)
        node.setCheckState(0, Qt.Checked if checked else Qt.Unchecked)
        if payload is not None:
            node.setData(0, ROLE_PAYLOAD, payload)
        return node

    def _on_changed(self, item: QTreeWidgetItem, column: int):
        if self._guard or column != 0:
            return
        self._guard = True
        try:
            state = item.checkState(0)
            if state != Qt.PartiallyChecked:
                self._set_subtree(item, state)
            self._refresh_parents(item.parent())
        finally:
            self._guard = False
        self.checked_changed.emit(len(self.checked_payloads()))

    def _set_subtree(self, node: QTreeWidgetItem, state):
        for i in range(node.childCount()):
            ch = node.child(i)
            ch.setCheckState(0, state)
            self._set_subtree(ch, state)

    def _refresh_parents(self, node: QTreeWidgetItem | None):
        while node is not None:
            states = {node.child(i).checkState(0)
                      for i in range(node.childCount())}
            if states == {Qt.Checked}:
                node.setCheckState(0, Qt.Checked)
            elif states == {Qt.Unchecked}:
                node.setCheckState(0, Qt.Unchecked)
            else:
                node.setCheckState(0, Qt.PartiallyChecked)
            node = node.parent()

    # -- toplu işlem --------------------------------------------------------
    def check_all(self, on: bool):
        self._guard = True
        try:
            state = Qt.Checked if on else Qt.Unchecked
            for i in range(self.topLevelItemCount()):
                node = self.topLevelItem(i)
                node.setCheckState(0, state)
                self._set_subtree(node, state)
        finally:
            self._guard = False
        self.checked_changed.emit(len(self.checked_payloads()))

    def checked_payloads(self) -> list:
        out = []
        it = QTreeWidgetItemIterator(self)
        while it.value():
            node = it.value()
            if node.checkState(0) == Qt.Checked:
                payload = node.data(0, ROLE_PAYLOAD)
                if payload is not None:
                    out.append(payload)
            it += 1
        return out

    def set_checked_payloads(self, wanted: Iterable):
        want = set(wanted)
        self._guard = True
        try:
            it = QTreeWidgetItemIterator(self)
            while it.value():
                node = it.value()
                payload = node.data(0, ROLE_PAYLOAD)
                node.setCheckState(
                    0, Qt.Checked if payload in want else Qt.Unchecked)
                it += 1
            for i in range(self.topLevelItemCount()):
                self._refresh_parents_down(self.topLevelItem(i))
        finally:
            self._guard = False
        self.checked_changed.emit(len(self.checked_payloads()))

    def _refresh_parents_down(self, node: QTreeWidgetItem):
        for i in range(node.childCount()):
            self._refresh_parents_down(node.child(i))
        if node.childCount():
            states = {node.child(i).checkState(0)
                      for i in range(node.childCount())}
            if states == {Qt.Checked}:
                node.setCheckState(0, Qt.Checked)
            elif states != {Qt.Unchecked}:
                node.setCheckState(0, Qt.PartiallyChecked)
