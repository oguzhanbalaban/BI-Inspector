"""CMS bağlantısı sayfası — bağlantı bilgilerinin TEK kaynağı.

Sunucu/kullanıcı/kimlik türü kalıcı ayarlarda bir LİSTE olarak durur; hem
CMS sihirbazı hem universe okuma penceresi buradan okur. Parola diske
hiç yazılmaz — istenirse yalnız oturum belleğinde, bağlantı başına tutulur.
Yani her açılışta SADECE parola sorulur.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QLineEdit, QMessageBox

from .. import tokens as T
from .. import widgets as W
from ...ui import connection as conn
from ...ui.i18n import t


class _TestWorker(QThread):
    """Bağlantı sınaması arka planda — arayüz donmasın."""

    done = Signal(bool, str)

    def __init__(self, host, user, password, auth, parent=None):
        super().__init__(parent)
        self._args = (host, user, password, auth)

    def run(self):
        from ...parser import cms_download as cms
        try:
            ok, msg = cms.test_connection(*self._args)
        except Exception as exc:        # noqa: BLE001 — kullanıcıya göster
            ok, msg = False, str(exc)
        self.done.emit(ok, msg)


class ConnectionPage(W.Page):
    """Kayıtlı bağlantılar ve sınama."""

    changed = Signal()      # bağlantı kaydedilince/seçilince

    def __init__(self, on_status: Callable[[str], None] | None = None,
                 parent=None):
        super().__init__(t("page.conn"), t("conn.hint"), parent=parent)
        self._on_status = on_status or (lambda _s: None)
        self._items: list = []
        self._worker: _TestWorker | None = None

        # ------------------------------------------------- kayıtlı bağlantı
        pick_card = W.Card(t("conn.saved_list"))
        row = W.hbox(gap=T.SP.sm)
        self.picker = QComboBox()
        self.picker.setMinimumWidth(T.px(320))
        self.picker.currentIndexChanged.connect(self._pick_changed)
        row.addWidget(self.picker, 1)
        row.addWidget(W.button(t("conn.new"), "", "plus", self.new_connection))
        row.addWidget(W.button(t("conn.delete"), "danger", "trash",
                               self.delete_connection))
        pick_card.add_layout(row)
        self.add(pick_card)

        # ------------------------------------------------------------- form
        cur = conn.load()
        form_card = W.Card(t("conn.title"))
        grid = W.FormGrid()
        self.host = QLineEdit(cur["host"])
        self.user = QLineEdit(cur["user"])
        self.password = QLineEdit(cur["password"])
        self.password.setEchoMode(QLineEdit.Password)
        self.auth = QComboBox()
        from ...parser import cms_download as cms
        self.auth.addItems(list(cms.AUTH_TYPES))
        if cur["auth"] in cms.AUTH_TYPES:
            self.auth.setCurrentText(cur["auth"])
        grid.add(t("cms.host"), self.host)
        grid.add(t("cms.user"), self.user)
        grid.add(t("cms.password"), self.password)
        grid.add(t("cms.auth"), self.auth)
        self.remember = QCheckBox(t("conn.remember_pass"))
        self.remember.setChecked(conn.has_password())
        grid.add_full(self.remember)
        form_card.add(grid)
        self.add(form_card)

        self.status = W.Banner("", "info")
        self.add(self.status)
        self.add_stretch()

        self.btn_test = W.button(t("conn.test"), "", "plug", self.test)
        self.add_command(self.btn_test)
        self.command_stretch()
        self.add_command(W.button(t("common.save"), "primary", "save",
                                  self.save))
        self.refresh()

    # ------------------------------------------------------------ erişim
    def values(self) -> dict:
        return {"host": self.host.text().strip(),
                "user": self.user.text().strip(),
                "password": self.password.text(),
                "auth": self.auth.currentText()}

    def refresh(self):
        items = conn.list_all()
        self._items = items
        self.picker.blockSignals(True)
        self.picker.clear()
        self.picker.addItems([conn.label(c) for c in items])
        active = conn.last()
        if active:
            self.picker.setCurrentText(conn.label(active))
        self.picker.blockSignals(False)
        self._refresh_status()

    def _refresh_status(self):
        n = len(conn.list_all())
        summary = conn.summary()
        if summary:
            text = f"{t('conn.saved')}  {summary}   ({n} {t('conn.count')})"
            tone = "ok"
        else:
            text, tone = t("conn.none"), "info"
        if conn.has_password():
            text += "\n" + t("conn.pass_kept")
        self.status.set_text(text)
        self.status.set_tone(tone)

    # ----------------------------------------------------------- davranış
    def _pick_changed(self, idx: int):
        if idx < 0 or idx >= len(self._items):
            return
        c = self._items[idx]
        self.host.setText(c.get("host", ""))
        self.user.setText(c.get("user", ""))
        self.auth.setCurrentText(c.get("auth") or self.auth.itemText(0))
        self.password.setText(conn.password_for(c))
        self.remember.setChecked(conn.has_password(c))
        conn.set_last(c)
        self._refresh_status()
        self.changed.emit()

    def new_connection(self):
        self.host.clear()
        self.user.clear()
        self.password.clear()
        self.auth.setCurrentIndex(0)
        self.remember.setChecked(False)
        self.picker.setCurrentIndex(-1)
        self.host.setFocus()

    def delete_connection(self):
        idx = self.picker.currentIndex()
        if idx < 0 or idx >= len(self._items):
            return
        c = self._items[idx]
        ok = QMessageBox.question(
            self, t("app.title"),
            t("conn.delete_confirm") + "\n\n" + conn.label(c),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ok != QMessageBox.Yes:
            return
        conn.remove(c)
        self.new_connection()
        self.refresh()
        self.changed.emit()

    def save(self):
        v = self.values()
        if not v["host"]:
            QMessageBox.information(self, t("app.title"), t("cms.need_host_user"))
            return
        c = conn.add(v["host"], v["user"], v["auth"])
        if self.remember.isChecked():
            conn.remember_password(v["password"], c)
        else:
            conn.forget_password(c)
        self.refresh()
        self._on_status(t("cms.save_conn_ok"))
        W.Toast(self.window(), t("cms.save_conn_ok"))
        self.changed.emit()

    def test(self):
        v = self.values()
        if not v["host"] or not v["user"]:
            QMessageBox.information(self, t("app.title"), t("cms.need_host_user"))
            return
        self.btn_test.setEnabled(False)
        self.btn_test.setText(t("conn.testing"))
        self.status.set_text(t("conn.testing"))
        self.status.set_tone("info")
        self._worker = _TestWorker(v["host"], v["user"], v["password"],
                                   v["auth"], self)
        self._worker.done.connect(self._test_done)
        self._worker.start()

    def _test_done(self, ok: bool, msg: str):
        self.btn_test.setEnabled(True)
        self.btn_test.setText(t("conn.test"))
        self.status.set_text(msg)
        self.status.set_tone("ok" if ok else "danger")
        self._on_status(msg.splitlines()[0] if msg else "")
        W.Toast(self.window(), msg.splitlines()[0] if msg else "",
                "ok" if ok else "danger")

    def on_show(self):
        self.refresh()
