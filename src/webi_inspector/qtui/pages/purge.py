"""Purge sayfası — WebI ana raporlarının saklı verisini boşaltır.

Sunucuya YAZAR. Bu yüzden üç kapı vardır: önce listelenir, istenirse
kaydetmeden denenir, gerçek işlem ayrıca onaylatılır. Kurallar ve ölçümler
`parser/webi_purge.py` içindedir.
"""

from __future__ import annotations

import os
from datetime import datetime
from typing import Callable

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QLineEdit, QMessageBox, QProgressBar,
    QSizePolicy, QSpinBox, QSplitter, QWidget,
)

from .. import tokens as T
from .. import widgets as W
from ..logpane import LogPane
from ..trees import CheckTree
from ...ui.i18n import t


class _PurgeWorker(QThread):
    logged = Signal(str)
    progressed = Signal(int, int)
    listed = Signal(object)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, conn: dict, mode: str, reports=(), backup: str = "",
                 parent=None):
        super().__init__(parent)
        self._conn, self._mode = conn, mode
        self._reports, self._backup = list(reports), backup
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def _yedekle(self, raporlar, klasor):
        from ...parser import cms_download as cms
        c = self._conn
        ad = c["host"].split("//")[-1].split("/")[0].split(":")[0]
        res = cms.download(
            c.get("cms") or ad + ":6400", c["user"], c["password"], c["auth"],
            klasor, ids=[r.id for r in raporlar], incremental=False,
            log=self.logged.emit, cancel=lambda: self._cancel)
        self.logged.emit(res.message or "")

    def run(self):
        from ...parser import webi_purge as purge
        from ...parser.rest_client import RestClient
        c = self._conn
        try:
            with RestClient(c["host"], c["user"], c["password"], c["auth"],
                            c["port"]) as rest:
                if self._mode == "list":
                    self.listed.emit(purge.raporlari_listele(rest))
                    return
                self.done.emit(purge.calistir(
                    rest, self._reports, deneme=self._mode == "dry",
                    yedek_klasoru=self._backup,
                    yedekle=self._yedekle if self._backup else None,
                    ilerleme=lambda d, n, _a: self.progressed.emit(d, n),
                    log=self.logged.emit, iptal=lambda: self._cancel))
        except Exception as exc:                 # noqa: BLE001
            self.failed.emit(str(exc) or type(exc).__name__)


class PurgePage(W.Page):
    def __init__(self, on_status: Callable | None = None, parent=None):
        super().__init__(t("purge.title"), t("purge.intro"), parent=parent,
                         scroll=True)
        self._on_status = on_status or (lambda *_a, **_k: None)
        self._reports: list = []
        self._nodes: dict = {}
        self._cms = ""
        self._worker: _PurgeWorker | None = None

        card = W.Card(t("purge.server"))
        grid = W.FormGrid(130)
        self.host = QLineEdit()
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(6405)
        self.port.setToolTip(t("purge.port_tip"))
        self.user = QLineEdit()
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.auth = QComboBox()
        self.auth.addItems(["secEnterprise", "secWinAD", "secLDAP", "secSAPR3"])
        grid.add(t("purge.server"), self.host)
        grid.add(t("purge.port"), self.port)
        grid.add(t("cms.user"), self.user)
        grid.add(t("cms.password"), self.password)
        grid.add(t("cms.auth"), self.auth)
        row = QWidget()
        rl = W.hbox(row, gap=T.SP.sm)
        self.backup_on = QCheckBox(t("purge.backup_on"))
        self.backup_on.setChecked(True)
        self.backup_dir = QLineEdit(os.path.join(
            os.path.expanduser("~"), "Documents", "BI-Inspector", "purge-yedek"))
        self.backup_on.toggled.connect(self.backup_dir.setEnabled)
        rl.addWidget(self.backup_on)
        rl.addWidget(self.backup_dir, 1)
        rl.addWidget(W.button(t("common.browse"), "", "folder_open",
                              self._pick_backup))
        grid.add(t("purge.backup"), row)
        card.add(grid)
        self.add(card)

        tools = QWidget()
        tl = W.hbox(tools, gap=T.SP.sm)
        self.find = QLineEdit()
        self.find.setPlaceholderText(t("purge.find"))
        self.find.textChanged.connect(self._filter)
        self.personal = QCheckBox(t("purge.personal"))
        self.personal.toggled.connect(self._fill)
        tl.addWidget(self.find, 1)
        tl.addWidget(self.personal)
        tl.addWidget(W.button(t("purge.all"), "", "", lambda: self._check(True)))
        tl.addWidget(W.button(t("purge.none"), "", "", lambda: self._check(False)))
        self.add(tools)

        self.split = QSplitter(Qt.Vertical, self)
        self.split.setChildrenCollapsible(False)
        self.tree = CheckTree([t("purge.col_name"), t("purge.col_date"),
                               t("purge.col_result")], [420, 160, 320])
        self.tree.setMinimumHeight(T.px(280))
        self.tree.checked_changed.connect(lambda _n: self._refresh())
        self.split.addWidget(self.tree)
        self.log = LogPane(t("cms.joblog"), parent=self.split)
        self.split.addWidget(self.log)
        self.split.setStretchFactor(0, 3)
        self.split.setStretchFactor(1, 2)
        self.split.setMinimumHeight(T.px(500))
        self.split.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.add(self.split)
        self.body.setStretchFactor(self.split, 1)

        self.progress = QProgressBar(self)
        self.progress.setVisible(False)
        self.add(self.progress)

        self.btn_list = W.button(t("purge.list"), "", "refresh", self.load)
        self.btn_dry = W.button(t("purge.dry"), "", "", self.dry_run)
        self.btn_dry.setToolTip(t("purge.dry_tip"))
        self.btn_purge = W.button(t("purge.run"), "danger", "trash", self.start)
        self.btn_stop = W.button(t("restore.stop"), "", "stop", self.stop)
        for b in (self.btn_list, self.btn_dry, self.btn_purge, self.btn_stop):
            self.add_command(b)
        self.command_stretch()
        self._refresh()

    # ------------------------------------------------------------ bağlantı
    def apply_connection(self, values: dict):
        """Kaydedilen CMS bağlantısı; elle yazılmış sunucuyu EZMEZ."""
        if self.host.text().strip():
            return
        self._cms = values.get("host", "")
        self.host.setText(self._cms.split(":")[0])
        self.user.setText(values.get("user", ""))
        self.password.setText(values.get("password", ""))
        if values.get("auth"):
            self.auth.setCurrentText(values["auth"])

    def _conn(self) -> dict | None:
        host, user = self.host.text().strip(), self.user.text().strip()
        if not host or not user:
            QMessageBox.information(self, t("app.title"), t("cms.need_host_user"))
            return None
        # CMS adresi yalnız AYNI sunucuya aitse kullanılır.
        cms = self._cms if self._cms.split(":")[0].lower() == host.lower() else ""
        return {"host": host, "port": self.port.value(), "user": user, "cms": cms,
                "password": self.password.text(), "auth": self.auth.currentText()}

    def _pick_backup(self):
        d = QFileDialog.getExistingDirectory(self, t("purge.backup"),
                                             self.backup_dir.text().strip())
        if d:
            self.backup_dir.setText(d)

    # --------------------------------------------------------------- liste
    def busy(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def load(self):
        conn = self._conn()
        if conn and not self.busy():
            self._run(_PurgeWorker(conn, "list", parent=self))

    def _listed(self, reports):
        self._reports = reports
        self._fill()
        self.log.write(t("purge.found") % (
            len(reports), sum(1 for r in reports if r.kisisel),
            sum(1 for r in reports if r.kullanan)))

    def _fill(self, *_a):
        self.tree.clear()
        self._nodes = {}
        folders: dict = {}
        for r in self._reports:
            if r.kisisel and not self.personal.isChecked():
                continue
            parent, path = None, ""
            for part in r.klasor.split("/"):
                path += "/" + part
                if path not in folders:
                    folders[path] = self.tree.add_node(parent, [part, "", ""])
                parent = folders[path]
            self._nodes[r.id] = self.tree.add_node(
                parent, [r.ad, r.tarih, self._result(r)], payload=r.id)
        self.tree.expandAll()
        self._filter()
        self._refresh()

    @staticmethod
    def _result(r) -> str:
        from ...parser.webi_purge import kaynak_notu
        if r.durum == "bekliyor":
            return kaynak_notu(r) + t("purge.will_skip") if r.kullanan else ""
        return r.durum + (" — " + r.not_ if r.not_ else "")

    def _filter(self, *_a):
        q = self.find.text().strip().casefold()

        def walk(node) -> bool:
            own = q in node.text(0).casefold()
            kids = [walk(node.child(i)) for i in range(node.childCount())]
            show = own or any(kids)
            if own:                      # klasör adı tuttuysa içi de görünsün
                for i in range(node.childCount()):
                    node.child(i).setHidden(False)
            node.setHidden(not show)
            return show
        for i in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(i))

    def _check(self, on: bool):
        """Yalnız GÖRÜNEN raporlar: süzgeç açıkken gizliler seçilmesin."""
        want = set(self.tree.checked_payloads())
        for rid, node in self._nodes.items():
            if not node.isHidden():
                (want.add if on else want.discard)(rid)
        self.tree.set_checked_payloads(want)

    def selected(self) -> list:
        ids = set(self.tree.checked_payloads())
        return [r for r in self._reports if r.id in ids]

    # ------------------------------------------------------------- çalıştırma
    def dry_run(self):
        conn, reports = self._conn(), self.selected()
        if conn and reports and not self.busy():
            self._run(_PurgeWorker(conn, "dry", reports, parent=self))

    def start(self):
        from ...parser import cms_download as cms
        conn, reports = self._conn(), self.selected()
        if not conn or not reports or self.busy():
            return
        backup = ""
        if self.backup_on.isChecked():
            ok, msg = cms.environment_status()
            if not ok:
                QMessageBox.critical(self, t("app.title"),
                                     t("purge.no_backup_env") % msg)
                return
            backup = os.path.join(self.backup_dir.text().strip() or ".",
                                  datetime.now().strftime("%Y%m%d-%H%M%S"))
        text = t("purge.confirm") % (len(reports), conn["host"]) + "\n\n" + (
            t("purge.confirm_backup") % backup if backup
            else t("purge.confirm_nobackup"))
        if QMessageBox.warning(
                self, t("purge.confirm_title"), text,
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No) != QMessageBox.Yes:
            return
        self._run(_PurgeWorker(conn, "real", reports, backup, self))

    def _run(self, worker: _PurgeWorker):
        self._worker = worker
        worker.logged.connect(self.log.write)
        worker.progressed.connect(self._on_progress)
        worker.listed.connect(self._listed)
        worker.done.connect(self._finished)
        worker.failed.connect(self._failed)
        worker.finished.connect(self._refresh)
        self.progress.setRange(0, 0)
        self.progress.setVisible(True)
        worker.start()
        self._refresh()

    def stop(self):
        if self.busy():
            self._worker.cancel()
            self.btn_stop.setEnabled(False)
            self.log.write("--- " + t("purge.stopping"))

    def shutdown(self):
        """Uygulama kapanırken: süren raporun kapanmasını bekler."""
        if self.busy():
            self._worker.cancel()
            self._worker.wait(15000)

    def _on_progress(self, done: int, total: int):
        self.progress.setRange(0, max(total, 1))
        self.progress.setValue(done)
        self._update_results()
        self._on_status("Purge %d/%d" % (done, total), done, total)

    def _update_results(self):
        for r in self._reports:
            if r.id in self._nodes:
                self._nodes[r.id].setText(2, self._result(r))

    def _finished(self, res):
        self._update_results()
        self.log.write("--- " + res.message)
        if res.rapor_yolu:
            self.log.write(t("purge.report") % res.rapor_yolu)
        self._on_status(res.message)
        lines = ["• %s — %s" % (r.ad, r.not_) for r in res.raporlar
                 if r.durum == "hata"]
        box = QMessageBox.information if res.ok else QMessageBox.warning
        box(self, t("purge.title"), res.message + (
            "\n\n" + "\n".join(lines[:15]) if lines else ""))

    def _failed(self, message: str):
        self.log.write("HATA: " + message)
        self._on_status(message)
        QMessageBox.critical(self, t("purge.title"), message)

    def _refresh(self, *_a):
        busy, n = self.busy(), len(self.tree.checked_payloads())
        self.btn_list.setEnabled(not busy)
        self.btn_dry.setEnabled(not busy and n > 0)
        self.btn_purge.setEnabled(not busy and n > 0)
        self.btn_stop.setEnabled(busy)
        self.tree.setEnabled(not busy)
        if not busy:
            self.progress.setVisible(False)
        self.set_metric(t("purge.selected") % n if self._reports else "")

    def restyle(self):
        super().restyle()
        self.tree.refresh_metrics()
        self.log.restyle()
