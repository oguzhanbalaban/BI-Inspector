"""Ayarlar penceresi — SAP/Java dosya yollarının elle tanımlanması.

Otomatik arama başarısız olduğunda (ör. BOE farklı bir sürücüde kurulu) burada
girilen yollar kullanılır. Her satırda 'Otomatik Bul' uygulamanın kendi
tespitini dener, 'Gözat' elle seçtirir, altındaki durum satırı yolun gerçekten
var olup olmadığını SÖYLER.

NEDEN SATIR BAŞINA BİR KART:
    Eski Tk sürümünde altı yol tek bir ızgaradaydı; etiket, kutu, iki düğme,
    açıklama ve durum alt alta akıyor, hangi açıklamanın hangi kutuya ait
    olduğu karışıyordu. Her yol artık kendi çerçevesinde: adı, durumu, kutusu
    ve açıklaması bir arada.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QFrame, QLineEdit

from ...parser import settings as st
from ...ui.i18n import t
from .. import icons
from .. import tokens as T
from .. import widgets as W
from ..style import ui_font
from .base import Sheet, info as show_info, path_field


class _PathRow(QFrame):
    """Tek bir yol ayarı: ad + durum + kutu + Gözat/Bul + açıklama."""

    changed = Signal()

    def __init__(self, key: str, kind: str, value: str = "", parent=None):
        super().__init__(parent)
        self.key, self.kind = key, kind
        self.setObjectName("Inset")
        lay = W.vbox(self, gap=T.SP.sm,
                     margins=(T.SP.md, T.SP.md, T.SP.md, T.SP.md))

        # --- ad satırı: tür simgesi + ad + durum -------------------------
        head = W.hbox(gap=T.SP.sm)
        icon_label = W.label("", "body")
        icon_label.setPixmap(icons.pixmap(
            "folder" if kind == "dir" else "file", T.px(15),
            T.palette().ink_3, self.devicePixelRatioF()))
        icon_label.setToolTip(t("set.pick_dir") if kind == "dir"
                              else t("set.pick_file"))
        head.addWidget(icon_label)
        name = W.label(t("path." + key + ".label"), "body")
        name.setFont(ui_font("body_em"))
        head.addWidget(name)
        head.addStretch(1)
        self.dot = W.StatusDot("neutral", self)
        head.addWidget(self.dot)
        self.status = W.label("", "faint")
        head.addWidget(self.status)
        lay.addLayout(head)

        # --- giriş satırı -------------------------------------------------
        row = W.hbox(gap=T.SP.sm)
        self.edit = QLineEdit(value, self)
        self.edit.setObjectName("Mono")      # içerik makine jetonu: yol
        self.edit.setClearButtonEnabled(True)
        self.edit.setPlaceholderText(t("set.empty"))
        self.edit.textChanged.connect(lambda _s: self.changed.emit())
        row.addWidget(self.edit, 1)
        self.btn_browse = W.button(t("common.browse"), "", "folder_open",
                                   self._browse)
        self.btn_detect = W.button(t("set.autodetect"), "", "search",
                                   self._detect)
        row.addWidget(self.btn_browse)
        row.addWidget(self.btn_detect)
        lay.addLayout(row)

        desc = W.label(t("path." + key + ".desc"), "faint", wrap=True)
        lay.addWidget(desc)

        self.refresh()

    # -- değer -------------------------------------------------------------
    def value(self) -> str:
        return self.edit.text().strip()

    def set_value(self, text: str):
        self.edit.setText(text)

    def clear(self):
        self.edit.clear()

    # -- işlemler -----------------------------------------------------------
    def _browse(self):
        if self.kind == "dir":
            p = QFileDialog.getExistingDirectory(self, t("set.pick_dir"),
                                                 self.value() or "")
        else:
            p, _ = QFileDialog.getOpenFileName(self, t("set.pick_file"),
                                               self.value() or "",
                                               t("dlg.all_files") + " (*.*)")
        if p:
            self.set_value(os.path.normpath(p))
            self.refresh()

    def _detect(self):
        """Bu ayar boşken uygulamanın bulacağı değeri gösterir/doldurur."""
        from ...parser import cms_download as cms
        finder = {
            "lcm_cli": cms.find_lcm_cli,
            "java_exe": cms.find_java,
            "boe_java_lib": cms.find_boe_lib,
            # Tk sürümünde bu satır eksikti ve 'Otomatik Bul' hep boş dönüyordu;
            # SL SDK tespiti zaten vardı, yalnız düğmeye bağlanmamıştı.
            "sl_sdk_lib": getattr(cms, "find_sl_sdk", lambda: None),
            "boe_home": lambda: (cms.boe_roots() or [None])[0],
            "export_dir": lambda: None,
        }.get(self.key, lambda: None)
        found = finder()
        if found:
            self.set_value(found)
            self.refresh()
        else:
            show_info(self, t("set.not_detected"), t("menu.settings"))

    # -- durum --------------------------------------------------------------
    def refresh(self):
        p = self.value()
        if not p:
            tone, text = "neutral", t("set.empty")
        elif os.path.exists(p):
            tone, text = "ok", t("set.found")
        else:
            tone, text = "danger", t("set.not_found")
        self.dot.set_tone(tone)
        self.status.setText(text)
        # Rengi QSS rolünden alıyoruz (ham renk yazmak koyu temada okunmaz bir
        # ton üretirdi); nesne adı değişince stilin yeniden uygulanması şart.
        self.status.setObjectName({"ok": "Ok", "danger": "Danger"}.get(
            tone, "Faint"))
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def missing(self) -> bool:
        p = self.value()
        return bool(p) and not os.path.exists(p)


class SettingsDialog(Sheet):
    """Kalıcı yol ayarları. `open()` kaydedildiyse True döndürür."""

    def __init__(self, parent=None, on_saved=None):
        super().__init__(parent, title=t("set.title"), subtitle=t("set.hint"),
                         icon_name="settings", size=(900, 640))
        self.on_saved = on_saved
        cur = st.load()

        self.rows: dict[str, _PathRow] = {}
        for key, _lbl, _dsc, kind in st.PATH_KEYS:
            row = _PathRow(key, kind, cur.get(key, "") or "", self)
            row.changed.connect(row.refresh)
            self.rows[key] = row
            self.add(row)

        # Ayar dosyasının yeri — "neden değişmedi?" sorusunun cevabı burada.
        where = W.hbox(gap=T.SP.sm)
        where.addWidget(W.label(t("set.saved_to"), "faint"))
        where.addWidget(path_field(st.settings_path(), self), 1)
        where.addWidget(W.icon_button("copy", t("common.copy"),
                                      self._copy_path))
        self.add_layout(where)
        self.add_stretch()

        # --- komut çubuğu (kaydırılmaz) ----------------------------------
        self.add_command(W.button(t("set.clear_all"), "", "trash",
                                  self._clear_all))
        self.add_command(W.button(t("set.refresh"), "", "refresh",
                                  self._refresh_status))
        self.command_stretch()
        self.add_command(W.button(t("common.cancel"), "", "", self.reject))
        self.btn_save = self.add_command(
            W.button(t("common.save"), "primary", "save", self._save))
        self.btn_save.setDefault(True)

    # ------------------------------------------------------------ yardımcılar
    def _copy_path(self):
        QApplication.clipboard().setText(st.settings_path())
        self.toast(t("common.copy"))

    def _clear_all(self):
        for row in self.rows.values():
            row.clear()
        self._refresh_status()

    def _refresh_status(self):
        for row in self.rows.values():
            row.refresh()

    def _save(self):
        data = st.load().copy()
        missing = []
        for key, row in self.rows.items():
            p = row.value()
            if p:
                data[key] = p
                if not os.path.exists(p):
                    missing.append(f"{key}: {p}")
            else:
                data.pop(key, None)
        if missing and not self.ask(
                t("set.missing_confirm") + "\n\n" + "\n".join(missing)
                + "\n\n" + t("set.save_anyway")):
            return
        ok, info_text = st.save(data)
        if not ok:
            self.error(t("set.save_failed") + "\n" + info_text)
            return
        if self.on_saved:
            self.on_saved()
        show_info(self, t("set.saved") + "\n" + info_text, t("menu.settings"))
        self.accept()

    # ------------------------------------------------------------------ açma
    @staticmethod
    def open(parent, on_saved=None) -> bool:        # noqa: A003 - QDialog.open
        """Kipli açar; kaydedildiyse True döndürür."""
        dlg = SettingsDialog(parent, on_saved)
        return dlg.exec() == QDialog.Accepted


def open_settings(parent, on_saved=None) -> bool:
    """Tk `settings_dialog.open_settings` ile aynı imza — çağıranlar bozulmasın."""
    return SettingsDialog.open(parent, on_saved)
