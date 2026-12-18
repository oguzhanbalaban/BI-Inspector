"""Geri yükleme sayfası — göç paketlerini HEDEF CMS'e yükler.

Kaynak sihirbazından AYRI durur, çünkü hedef başka bir sistemdir: aynı
bağlantı alanlarını paylaşmak "yanlışlıkla kaynağa yazma" riskini getirirdi.

Bu sayfa indirmeden farklı olarak karşı tarafa YAZIYOR; başlamadan önce
nereye ve kaç paket yazılacağı açıkça onaylatılır.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QLineEdit, QMessageBox, QProgressBar,
    QSizePolicy, QSplitter, QWidget,
)

from .. import tokens as T
from .. import widgets as W
from ..content_opts import ContentOptionsBox
from ..logpane import LogPane
from ..table import Column, DataTable
from ...ui.i18n import t


class _ImportWorker(QThread):
    logged = Signal(str)
    progressed = Signal(int, int)
    done = Signal(object)

    def __init__(self, args, packages, overwrite: bool, options=None,
                 parent=None):
        super().__init__(parent)
        self._args = args
        self._packages = packages
        self._overwrite = overwrite
        self._options = options
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        from ...parser import cms_restore as geri
        host, user, pwd, auth, indir = self._args
        try:
            res = geri.run_import(
                host, user, pwd, auth, indir, self._packages, resume=True,
                overwrite=self._overwrite, options=self._options,
                progress=lambda d, tot, _n: self.progressed.emit(int(d),
                                                                 int(tot)),
                log=self.logged.emit, cancel=lambda: self._cancel)
        except Exception as exc:                 # noqa: BLE001
            res = geri.ImpResult(indir=indir, message=str(exc))
        self.done.emit(res)


class RestorePage(W.Page):
    def __init__(self, on_status: Callable | None = None, parent=None):
        # Sayfa KAYDIRILIR: 900x560'lik bir sunucu konsolunda hedef sistem
        # formu ayracın altında eziliyor, satırlar yarıdan kesiliyordu.
        super().__init__(t("page.restore"), t("restore.intro"), parent=parent,
                         scroll=True)
        self._on_status = on_status or (lambda *_a, **_k: None)
        self._packages: list = []
        self._worker: _ImportWorker | None = None

        # ----------------------------------------------------- hedef sistem
        card = W.Card(t("restore.target"))
        grid = W.FormGrid(130)
        self.host = QLineEdit()
        self.user = QLineEdit()
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.auth = QComboBox()
        self.auth.addItems(["secEnterprise", "secWinAD", "secLDAP", "secSAPR3"])
        grid.add(t("cms.host"), self.host)
        grid.add(t("cms.user"), self.user)
        grid.add(t("cms.password"), self.password)
        grid.add(t("cms.auth"), self.auth)

        dirrow = QWidget()
        dl = W.hbox(dirrow, gap=T.SP.sm)
        self.folder = QLineEdit()
        dl.addWidget(self.folder, 1)
        dl.addWidget(W.button(t("common.browse"), "", "folder_open",
                              self.pick_folder))
        dl.addWidget(W.button(t("restore.scan"), "", "refresh", self.scan))
        grid.add(t("restore.folder"), dirrow)
        card.add(grid)
        self.add(card)

        # ------------------------------------------------- paketler + kayıt
        self.split = QSplitter(Qt.Vertical, self)
        self.split.setChildrenCollapsible(False)
        self.table = DataTable([
            Column("order", t("restore.col_order"), 50, align="right",
                   getter=lambda p: p.order),
            Column("filename", t("restore.col_file"), 300, stretch=True,
                   mono=True, getter=lambda p: p.filename),
            Column("label", t("restore.col_folder"), 280, stretch=True,
                   getter=lambda p: p.label),
            Column("size", t("restore.col_size"), 90, align="right",
                   getter=lambda p: f"{p.size / 1048576:.2f} MB"),
            Column("status", t("restore.col_status"), 170,
                   getter=lambda p: p.status
                   + (f" — {p.note}" if getattr(p, "note", "") else "")),
        ])
        # Hangi yetkilerin UYGULANACAĞI burada seçilir. Paketin içinde ne
        # olduğu dışa aktarmada belirlenir; burası "neyi uygula" sorusudur.
        # GİRDİ olduğu için tablo ve iş kaydından ÖNCE duruyor.
        self.opts = ContentOptionsBox("import", self)
        self.add(self.opts)

        self.table.setMinimumHeight(T.px(130))
        self.split.addWidget(self.table)
        self.log = LogPane(t("cms.joblog"), parent=self.split)
        self.split.addWidget(self.log)
        self.split.setStretchFactor(0, 2)
        self.split.setStretchFactor(1, 3)
        self.split.setMinimumHeight(T.px(340))
        self.split.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.add(self.split)
        self.body.setStretchFactor(self.split, 1)

        self.note = W.label("", "muted", wrap=True)
        self.add(self.note)

        self.progress = QProgressBar(self)
        self.progress.setVisible(False)
        self.add(self.progress)

        # ----------------------------------------------------- komut çubuğu
        self.btn_start = W.button(t("restore.start"), "primary", "upload",
                                  self.start)
        self.btn_start.setEnabled(False)
        self.add_command(self.btn_start)
        self.btn_stop = W.button(t("restore.stop"), "danger", "stop", self.stop)
        self.btn_stop.setEnabled(False)
        self.add_command(self.btn_stop)
        self.overwrite = QCheckBox(t("restore.overwrite"))
        self.overwrite.setChecked(True)
        self.add_command(self.overwrite)
        self.command_stretch()

    # ------------------------------------------------------------- tarama
    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, t("restore.folder"),
                                             self.folder.text().strip())
        if d:
            self.folder.setText(d)
            self.scan()

    def scan(self):
        """Klasördeki paketleri YÜKLEME SIRASINA dizip gösterir."""
        from ...parser import cms_restore as geri
        path = self.folder.text().strip()
        self._packages = geri.scan_packages(path) if path else []
        self.table.set_rows(self._packages)
        if not self._packages:
            self.note.setText(t("restore.none"))
            self.btn_start.setEnabled(False)
            self.set_metric("")
            return
        total = sum(p.size for p in self._packages)
        info = t("restore.found") % (len(self._packages), total / 1048576)
        if not any(p.is_skeleton for p in self._packages):
            info += "\n" + t("restore.no_skeleton")
        self.note.setText(info)
        self.btn_start.setEnabled(True)
        self.set_metric(str(len(self._packages)))

    # -------------------------------------------------------------- yükleme
    def start(self):
        from ...parser import cms_download as cms
        if (self._worker and self._worker.isRunning()) or not self._packages:
            return
        host = self.host.text().strip()
        user = self.user.text().strip()
        if not host or not user:
            QMessageBox.information(self, t("app.title"),
                                    t("cms.need_host_user"))
            return
        if not cms.find_lcm_cli():
            QMessageBox.critical(self, t("app.title"),
                                 cms.lcm_environment_status()[1])
            return
        # HEDEF SİSTEM DEĞİŞİYOR. Nereye yazacağımızı açıkça soruyoruz.
        ok = QMessageBox.question(
            self, t("restore.confirm_title"),
            t("restore.confirm") % (len(self._packages), host),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ok != QMessageBox.Yes:
            return

        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.btn_stop.setText(t("restore.stop"))
        self.progress.setVisible(True)
        self.progress.setRange(0, len(self._packages))
        self.progress.setValue(0)
        self._worker = _ImportWorker(
            (host, user, self.password.text(), self.auth.currentText(),
             self.folder.text().strip()),
            self._packages, self.overwrite.isChecked(),
            self.opts.values(), self)
        self._worker.logged.connect(self.log.write)
        self._worker.progressed.connect(self._on_progress)
        self._worker.done.connect(self._finish)
        self._worker.start()

    def stop(self):
        if self._worker is None or not self._worker.isRunning():
            return
        self._worker.cancel()
        self.btn_stop.setEnabled(False)
        self.btn_stop.setText(t("restore.stopping"))
        self.log.write("--- " + t("restore.stop_requested"))

    def _on_progress(self, done: int, total: int):
        self.progress.setRange(0, max(total, 1))
        self.progress.setValue(done)
        self.set_metric(f"{done}/{total}")
        # Durum sütunu paket nesnelerinden okunuyor; model tazelensin.
        self.table.set_rows(self._packages)
        self._on_status(f"{t('status.downloading')} {done}/{total}", done, total)

    def _finish(self, res):
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.btn_stop.setText(t("restore.stop"))
        self.progress.setVisible(False)
        self.table.set_rows(self._packages)
        self.log.write("--- " + (res.message or ""))
        if getattr(res, "report_path", ""):
            self.log.write(t("restore.report") % res.report_path)
        self._on_status(res.message or "")
        W.Toast(self.window(), (res.message or "").splitlines()[0] or "",
                "ok" if getattr(res, "ok", False) else "danger")

    def restyle(self):
        super().restyle()
        self.table.refresh_metrics()
        self.log.restyle()
