"""Göç planı onay penceresi.

NEDEN VAR: kullanıcı "göçü başlattığımızda önce bize bir plan çıksa onu
görsek çok iyi olur, planı gördükten sonra onay vererek başlatalım" dedi.
Göç saatler sürebilen ve sunucuda yer tüketen bir iş; neyin taşınacağını
görmeden başlatmak pahalı bir kumar.

Ve: "bu cms klasörü ismi webintelligence olanlar ne? onları nasıl hariç
tutabiliriz?" — bu yüzden her satır tek tek işaretlenebiliyor, sistem ve
kişisel klasörler tek düğmeyle eleniyor.
"""

from __future__ import annotations

# Paket türleri tek kaynaktan: yeni bir tür eklenince burada da görünsün.
from ...parser.cms_migrate import ICERIK_TURLERI

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QPushButton,
    QAbstractItemView, QDialog, QFileDialog, QHeaderView, QLineEdit,
    QMessageBox, QTableView, QWidget,
)

from .. import tokens as T
from .. import widgets as W
from ...ui.i18n import t


def plan_type(p) -> str:
    """Paketin tür rozeti: «Kişisel», «Sistem» ya da boş.

    Kişisel önce bakılır: `User Folders/...` altındaki her şey zaten sistem
    listesindedir, ama kullanıcıya "kişisel klasör" demek çok daha anlaşılır.
    """
    if getattr(p, "folder_kind", "") == "FavoritesFolder" \
            or p.label.startswith("User Folders/"):
        return t("cms.plan_type_personal")
    if getattr(p, "system_reason", ""):
        return t("cms.plan_type_system")
    return ""


class _PlanModel(QAbstractTableModel):
    HEADERS = ("", "#", "cms.plan_col_file", "cms.plan_col_folder",
               "cms.plan_col_type", "cms.plan_col_count")

    def __init__(self, packages, parent=None):
        super().__init__(parent)
        self._all = [p for p in packages if p.filename]
        self._rows = list(self._all)
        self.picked: dict[int, bool] = {p.order: True for p in self._all}

    # -- Qt --------------------------------------------------------------
    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else 6

    def headerData(self, section, orient, role=Qt.DisplayRole):
        if orient != Qt.Horizontal or role != Qt.DisplayRole:
            return None
        key = self.HEADERS[section]
        return t(key) if "." in key else key

    def flags(self, index):
        f = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        if index.column() == 0:
            f |= Qt.ItemIsUserCheckable
        return f

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        p = self._rows[index.row()]
        col = index.column()
        on = self.picked.get(p.order, True)
        if role == Qt.CheckStateRole and col == 0:
            return Qt.Checked if on else Qt.Unchecked
        if role == Qt.DisplayRole:
            return ("", str(p.order), p.filename, p.label, plan_type(p),
                    str(p.expected) if p.kind in ICERIK_TURLERI else ""
                    )[col]
        if role == Qt.TextAlignmentRole and col in (1, 4, 5):
            return int(Qt.AlignCenter if col != 5
                       else Qt.AlignRight | Qt.AlignVCenter)
        if role == Qt.ForegroundRole:
            pal = T.palette()
            if not on:
                return QBrush(QColor(pal.ink_3))
            if plan_type(p):
                return QBrush(QColor(pal.ink_2))
        if role == Qt.ToolTipRole:
            bits = [p.label]
            if getattr(p, "system_reason", ""):
                bits.append(p.system_reason)
            if getattr(p, "note", ""):
                bits.append(p.note)
            return "\n".join(bits)
        return None

    def setData(self, index, value, role=Qt.EditRole):
        if role == Qt.CheckStateRole and index.column() == 0:
            p = self._rows[index.row()]
            self.picked[p.order] = (Qt.CheckState(value) == Qt.Checked)
            self.dataChanged.emit(index.siblingAtColumn(0),
                                  index.siblingAtColumn(5))
            return True
        return False

    # -- toplu ------------------------------------------------------------
    def set_filter(self, term: str):
        term = (term or "").strip().lower()
        self.beginResetModel()
        self._rows = [p for p in self._all
                      if not term or term in (p.label + " " + p.filename).lower()]
        self.endResetModel()

    def check_all(self, on: bool):
        """GÖRÜNEN satırları seçer/bırakır.

        Süzgeç açıkken gizli satırlara DOKUNMAZ: kullanıcı görmediği bir
        paketi seçmiş olmamalı (kod denetimi Y12, 18.12.2026 — süzgeç
        yüzünden görünmeyen, az önce çıkarılmış paketler geri seçiliyordu).
        """
        self.beginResetModel()
        for p in self._rows:
            self.picked[p.order] = on
        self.endResetModel()

    def drop_type(self, badge: str):
        """Rozeti eşleşen satırları kapatır — iskelete dokunmaz."""
        self.beginResetModel()
        for p in self._all:
            if p.kind != "iskelet" and plan_type(p) == badge:
                self.picked[p.order] = False
        self.endResetModel()

    def content_packages(self) -> list:
        return [p for p in self._all if p.kind in ICERIK_TURLERI]

    def selected_content(self) -> list:
        return [p for p in self.content_packages() if self.picked.get(p.order)]


class PlanDialog(QDialog):
    """Planı gösterir; `accepted_packages` onaylanan listeyi taşır."""

    def __init__(self, packages, tree=None, parent=None, *,
                 hedef: str = "", ustune_yaz: bool | None = None):
        super().__init__(parent)
        self.setWindowTitle(t("cms.plan_title"))
        self.setModal(True)
        self._packages = list(packages)
        self._tree = tree
        self.accepted_packages: list | None = None

        self.model = _PlanModel(packages, self)
        self.model.dataChanged.connect(lambda *_a: self._refresh_summary())
        self.model.modelReset.connect(self._refresh_summary)

        lay = W.vbox(self, gap=T.SP.md,
                     margins=(T.SP.xl, T.SP.lg, T.SP.xl, T.SP.lg))
        lay.addWidget(W.label(t("cms.plan_title"), "title"))
        # HEDEF ADIYLA YAZILIR. Bu pencere doğrudan göçte hedefe yazmadan
        # önceki TEK onaydır; hangi sunucuya ve üzerine yazarak mı gidileceği
        # burada görünmeli (kod denetimi Y13).
        if hedef:
            lay.addWidget(W.Banner(
                t("cms.plan_target") % (
                    hedef, t("cms.plan_overwrite_on") if ustune_yaz
                    else t("cms.plan_overwrite_off")), "warn"))
        self.summary = W.label("", "muted", wrap=True)
        lay.addWidget(self.summary)

        tools = QWidget(self)
        tl = W.hbox(tools, gap=T.SP.sm)
        tl.addWidget(W.button(t("cms.plan_all"), "", "check",
                              lambda: self.model.check_all(True)))
        tl.addWidget(W.button(t("cms.plan_none"), "", "close",
                              lambda: self.model.check_all(False)))
        tl.addSpacing(T.px(T.SP.md))
        tl.addWidget(W.button(
            t("cms.plan_drop_system"), "", "",
            lambda: self.model.drop_type(t("cms.plan_type_system"))))
        tl.addWidget(W.button(
            t("cms.plan_drop_personal"), "", "",
            lambda: self.model.drop_type(t("cms.plan_type_personal"))))
        tl.addStretch(1)
        self.filter_box = QLineEdit(tools)
        self.filter_box.setPlaceholderText(t("cms.plan_filter"))
        self.filter_box.setClearButtonEnabled(True)
        self.filter_box.setFixedWidth(T.px(220))
        self.filter_box.textChanged.connect(self.model.set_filter)
        tl.addWidget(self.filter_box)
        lay.addWidget(tools)

        lay.addWidget(W.label(t("cms.plan_system_hint"), "faint", wrap=True))

        self.view = QTableView(self)
        self.view.setModel(self.model)
        self.view.setAlternatingRowColors(True)
        self.view.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.view.setSelectionMode(QAbstractItemView.NoSelection)
        self.view.setShowGrid(False)
        self.view.verticalHeader().setVisible(False)
        self.view.verticalHeader().setDefaultSectionSize(T.row_height())
        hh = self.view.horizontalHeader()
        hh.setHighlightSections(False)
        for i, w in enumerate((40, 44, 240, 320, 90, 70)):
            self.view.setColumnWidth(i, T.px(w))
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        self.view.setMinimumHeight(T.px(220))
        lay.addWidget(self.view, 1)

        skipped = [p for p in self._packages if p.kind == "atlanan" and p.note]
        if skipped:
            n = sum(len(p.note.split("\n")) for p in skipped)
            lay.addWidget(W.label(t("cms.plan_skipped") % n, "faint", wrap=True))
        lay.addWidget(W.label(t("cms.plan_hint"), "faint", wrap=True))

        # Düğme satırı kaydırma alanının DIŞINDA: pencere ne kadar kısalırsa
        # kısalsın "Başlat" ekranda kalır.
        bar = QWidget(self)
        bl = W.hbox(bar, gap=T.SP.sm)
        self.btn_start = W.button(t("cms.plan_start"), "primary", "play",
                                  self._accept)
        bl.addWidget(self.btn_start)
        bl.addWidget(W.button(t("cms.plan_cancel"), "", "close", self.reject))
        bl.addStretch(1)
        bl.addWidget(W.button(t("cms.plan_save"), "", "save", self._save))
        lay.addWidget(bar)

        scr = self.screen().availableGeometry()
        self.resize(min(T.px(1040), scr.width() - 80),
                    min(T.px(700), scr.height() - 120))
        self.setMinimumSize(min(720, scr.width() - 80),
                            min(420, scr.height() - 120))
        # HİÇBİR DÜĞME VARSAYILAN DEĞİL. Qt, varsayılan atanmamış bir
        # pencerede ilk düğmeyi ("Tümünü al") kendiliğinden varsayılan yapar
        # ve Enter onu tetikler; süzgeç kutusunda Enter'a basan kullanıcı
        # seçimini bozardı. Göçü başlatmak her zaman açık bir tıklamadır.
        for dugme in self.findChildren(QPushButton):
            dugme.setAutoDefault(False)
            dugme.setDefault(False)
        self._refresh_summary()

    # -------------------------------------------------------------- davranış
    def _refresh_summary(self):
        content = self.model.content_packages()
        picked = self.model.selected_content()
        text = t("cms.plan_selected") % (
            len(picked), sum(p.expected for p in picked),
            len(content), sum(p.expected for p in content))
        orphans = getattr(self._tree, "orphans", None) if self._tree else None
        if orphans:
            text += " · " + t("cms.plan_orphans") % len(orphans)
        self.summary.setText(text)
        self.btn_start.setEnabled(bool(picked))

    def _chosen(self) -> list:
        # Seçilmeyen paketler listeden ÇIKARILIR; listede kalan her satır bir
        # iş demek (devam-etme durumu ve rapor dosya adına bakıyor).
        return [p for p in self._packages
                if not p.filename or self.model.picked.get(p.order, True)]

    def _accept(self):
        self.accepted_packages = self._chosen()
        self.accept()

    def _save(self):
        from ...parser import cms_migrate as mig
        path, _ = QFileDialog.getSaveFileName(
            self, t("cms.plan_save"), "GOC-PLANI.md", "Markdown (*.md)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(mig.plan_markdown(self._chosen()))
            QMessageBox.information(self, t("app.title"), path)
        except OSError as exc:
            QMessageBox.critical(self, t("app.title"), str(exc))
