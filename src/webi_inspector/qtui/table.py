"""Veri tablosu — büyük listeler için model/görünüm.

NEDEN MODEL/GÖRÜNÜM:
    Eski arayüz ttk.Treeview kullanıyordu; her satır için bir widget kurulur
    ve 12 000 nesnelik bir arşivde tablo doldurmak saniyeler sürerdi.
    QTableView yalnız GÖRÜNEN satırları çizer — satır sayısından bağımsız
    olarak anında açılır.

SÜTUN TANIMI:
    Column(key, title, width, align, stretch, mono, getter)
    `getter` satır nesnesinden değeri çeker; verilmezse `getattr(row, key)`.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from typing import Any, Callable, Sequence

from PySide6.QtCore import (
    QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, Signal,
)
from PySide6.QtGui import QAction, QBrush, QColor, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QHeaderView, QMenu, QTableView,
)

from . import tokens as T
from .style import ui_font


@dataclass
class Column:
    key: str
    title: str
    width: int = 140
    align: str = "left"          # left | right | center
    stretch: bool = False
    mono: bool = False
    getter: Callable[[Any], Any] | None = None

    def value(self, row) -> Any:
        if self.getter is not None:
            return self.getter(row)
        if isinstance(row, dict):
            return row.get(self.key, "")
        return getattr(row, self.key, "")


_ALIGN = {"left": Qt.AlignLeft | Qt.AlignVCenter,
          "right": Qt.AlignRight | Qt.AlignVCenter,
          "center": Qt.AlignCenter}


class TableModel(QAbstractTableModel):
    """Satır nesnelerini sütun tanımlarına göre gösterir.

    `tag_of(row)` satıra bir etiket döndürebilir: 'measure' sıcak renkle
    işaretlenir (kullanıcının açık isteği), 'muted' soluk gösterilir.
    """

    def __init__(self, columns: Sequence[Column], rows: Sequence = (),
                 tag_of: Callable[[Any], str] | None = None, parent=None):
        super().__init__(parent)
        self._cols = list(columns)
        self._rows = list(rows)
        self._tag_of = tag_of

    # -- Qt arayüzü -------------------------------------------------------
    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._cols)

    def headerData(self, section: int, orient, role=Qt.DisplayRole):
        if orient != Qt.Horizontal:
            return None
        if role == Qt.DisplayRole:
            return self._cols[section].title
        if role == Qt.TextAlignmentRole:
            return int(_ALIGN[self._cols[section].align])
        return None

    def data(self, index: QModelIndex, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        col = self._cols[index.column()]
        row = self._rows[index.row()]

        if role in (Qt.DisplayRole, Qt.ToolTipRole, Qt.EditRole):
            v = col.value(row)
            if v is None:
                return ""
            if isinstance(v, (int, float)) and role == Qt.DisplayRole:
                return f"{v:,}".replace(",", " ")
            return str(v)
        if role == Qt.TextAlignmentRole:
            return int(_ALIGN[col.align])
        if role == Qt.FontRole and col.mono:
            return ui_font("mono")
        if role == SORT_ROLE:
            v = col.value(row)
            return v if isinstance(v, (int, float)) else str(v).lower()

        tag = self._tag_of(row) if self._tag_of else ""
        p = T.palette()
        if role == Qt.BackgroundRole and tag == "measure":
            return QBrush(QColor(p.measure_bg))
        if role == Qt.ForegroundRole:
            if tag == "measure":
                return QBrush(QColor(p.measure_fg))
            if tag == "muted":
                return QBrush(QColor(p.ink_3))
        return None

    # -- veri -------------------------------------------------------------
    def set_rows(self, rows: Sequence):
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()

    def rows(self) -> list:
        return self._rows

    def row_at(self, index: int):
        return self._rows[index] if 0 <= index < len(self._rows) else None

    def columns(self) -> list[Column]:
        return self._cols


SORT_ROLE = Qt.UserRole + 11


class _Proxy(QSortFilterProxyModel):
    """Genel arama + sütun filtreleri."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSortRole(SORT_ROLE)
        self.setDynamicSortFilter(True)
        self._term = ""
        self._col_terms: dict[int, str] = {}

    def set_term(self, text: str):
        self._term = (text or "").strip().lower()
        self.invalidateFilter()

    def set_column_term(self, col: int, text: str):
        text = (text or "").strip().lower()
        if text:
            self._col_terms[col] = text
        else:
            self._col_terms.pop(col, None)
        self.invalidateFilter()

    def clear_terms(self):
        self._term = ""
        self._col_terms.clear()
        self.invalidateFilter()

    def filterAcceptsRow(self, row: int, parent: QModelIndex) -> bool:
        m = self.sourceModel()
        if m is None:
            return True
        n = m.columnCount()
        if self._col_terms:
            for c, term in self._col_terms.items():
                if c >= n:
                    continue
                v = str(m.data(m.index(row, c, parent), Qt.DisplayRole) or "")
                if term not in v.lower():
                    return False
        if not self._term:
            return True
        for c in range(n):
            v = str(m.data(m.index(row, c, parent), Qt.DisplayRole) or "")
            if self._term in v.lower():
                return True
        return False


class DataTable(QTableView):
    """Sıralanabilir, süzülebilir, kopyalanabilir tablo."""

    row_activated = Signal(object)
    selection_changed = Signal(object)

    def __init__(self, columns: Sequence[Column],
                 tag_of: Callable[[Any], str] | None = None, parent=None):
        super().__init__(parent)
        self.model_ = TableModel(columns, [], tag_of, self)
        self.proxy = _Proxy(self)
        self.proxy.setSourceModel(self.model_)
        self.setModel(self.proxy)

        self.setSortingEnabled(True)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setWordWrap(False)
        self.setTextElideMode(Qt.ElideRight)
        self.setShowGrid(False)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setCornerButtonEnabled(False)

        vh = self.verticalHeader()
        vh.setVisible(False)
        vh.setDefaultSectionSize(T.row_height())
        vh.setSectionResizeMode(QHeaderView.Fixed)

        hh = self.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setSectionsMovable(True)
        hh.setStretchLastSection(False)
        hh.setContextMenuPolicy(Qt.CustomContextMenu)
        hh.customContextMenuRequested.connect(self._column_menu)
        for i, c in enumerate(columns):
            self.setColumnWidth(i, T.px(c.width))
            hh.setSectionResizeMode(
                i, QHeaderView.Stretch if c.stretch else QHeaderView.Interactive)

        self.doubleClicked.connect(self._emit_activated)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._row_menu)

        copy = QAction(self)
        copy.setShortcut(QKeySequence.Copy)
        copy.setShortcutContext(Qt.WidgetShortcut)
        copy.triggered.connect(self.copy_selection)
        self.addAction(copy)

    # -- veri -------------------------------------------------------------
    def set_rows(self, rows: Sequence):
        self.model_.set_rows(rows)

    def visible_count(self) -> int:
        return self.proxy.rowCount()

    def total_count(self) -> int:
        return self.model_.rowCount()

    def current_row(self):
        idx = self.currentIndex()
        if not idx.isValid():
            return None
        return self.model_.row_at(self.proxy.mapToSource(idx).row())

    def selected_rows(self) -> list:
        seen, out = set(), []
        for idx in self.selectionModel().selectedIndexes():
            r = self.proxy.mapToSource(idx).row()
            if r not in seen:
                seen.add(r)
                out.append(self.model_.row_at(r))
        return out

    def visible_rows(self) -> list:
        out = []
        for r in range(self.proxy.rowCount()):
            src = self.proxy.mapToSource(self.proxy.index(r, 0)).row()
            out.append(self.model_.row_at(src))
        return out

    # -- süzme ------------------------------------------------------------
    def set_term(self, text: str):
        self.proxy.set_term(text)

    def set_column_term(self, key: str, text: str):
        for i, c in enumerate(self.model_.columns()):
            if c.key == key:
                self.proxy.set_column_term(i, text)
                return

    def clear_filters(self):
        self.proxy.clear_terms()

    # -- olaylar ----------------------------------------------------------
    def _emit_activated(self, index: QModelIndex):
        row = self.model_.row_at(self.proxy.mapToSource(index).row())
        if row is not None:
            self.row_activated.emit(row)

    def selectionChanged(self, selected, deselected):   # noqa: N802
        super().selectionChanged(selected, deselected)
        self.selection_changed.emit(self.current_row())

    # -- kopyala ----------------------------------------------------------
    def copy_selection(self):
        idxs = sorted(self.selectionModel().selectedIndexes(),
                      key=lambda i: (i.row(), i.column()))
        if not idxs:
            return
        lines, cur, buf = [], idxs[0].row(), []
        for i in idxs:
            if i.row() != cur:
                lines.append("\t".join(buf))
                buf, cur = [], i.row()
            buf.append(str(i.data(Qt.DisplayRole) or ""))
        lines.append("\t".join(buf))
        QApplication.clipboard().setText("\n".join(lines))

    def copy_all_visible(self):
        cols = self.model_.columns()
        out = ["\t".join(c.title for c in cols)]
        for row in self.visible_rows():
            out.append("\t".join(str(c.value(row) or "") for c in cols))
        QApplication.clipboard().setText("\n".join(out))

    def export_csv(self, path: str, delimiter: str = ";") -> int:
        cols = self.model_.columns()
        rows = self.visible_rows()
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=delimiter)
            w.writerow([c.title for c in cols])
            for row in rows:
                w.writerow([c.value(row) for c in cols])
        return len(rows)

    # -- menüler ----------------------------------------------------------
    def _row_menu(self, pos):
        from ..ui.i18n import t as tr
        m = QMenu(self)
        m.addAction(tr("table.copy_cells"), self.copy_selection)
        m.addAction(tr("table.copy_all"), self.copy_all_visible)
        m.addSeparator()
        m.addAction(tr("table.fit_columns"), self.fit_columns)
        m.exec(self.viewport().mapToGlobal(pos))

    def _column_menu(self, pos):
        from ..ui.i18n import t as tr
        m = QMenu(self)
        hh = self.horizontalHeader()
        for i, c in enumerate(self.model_.columns()):
            a = m.addAction(c.title)
            a.setCheckable(True)
            a.setChecked(not hh.isSectionHidden(i))
            a.toggled.connect(lambda on, s=i: hh.setSectionHidden(s, not on))
        m.addSeparator()
        m.addAction(tr("table.fit_columns"), self.fit_columns)
        m.exec(hh.mapToGlobal(pos))

    def fit_columns(self):
        self.resizeColumnsToContents()
        hh = self.horizontalHeader()
        cap = T.px(420)
        for i in range(self.model_.columnCount()):
            if self.columnWidth(i) > cap:
                self.setColumnWidth(i, cap)

    def refresh_metrics(self):
        """Yoğunluk/ölçek değişince satır yüksekliğini tazeler."""
        self.verticalHeader().setDefaultSectionSize(T.row_height())
