"""Universe içeriğini (nesne → SQL, tablo → kolon) okuma penceresi.

NEDEN CMS GEREKİYOR? — ölçülerek doğrulandı, tahmin değil:

LCMBIAR içindeki `.unx` dosyası universe'ün TÜM tanımını taşır (bu yüzden
başka bir ortama aktarılabiliyor). Ancak `.dfx`/`.blx` akışları şifrelidir ve
içlerindeki `Cipher` bloğu **anahtarın kendisini değil yalnızca bir anahtar
kimliğini** tutar (`MDCipher … LOCAL_KEY <keyId>`). Semantic Layer SDK dosyayı
açarken `SlSdkKeyProvider.retrieveKeyById()` çağırır; bu da anahtarı CMS'ten
ister. Oturum yoksa SDK `SLS 11002` verir.

Sonuç: **veri dosyanın içinde, anahtar CMS'te.** Bu yüzden bir CMS oturumu
şarttır — ama universe'ü yeniden İNDİRMEK gerekmez: elimizdeki `.unx` diske
çıkarılıp yerel olarak açılabilir (`mode=local`).

PAROLA: yalnız bu pencerenin kutusunda ve (kullanıcı isterse) sürecin
belleğinde yaşar. Diske yazılmaz, kayda düşmez, komut satırına geçmez —
`connection` modülünün sözleşmesi aynen korunuyor.

İŞ İPLİĞİ: okuma `QThread` üstünde döner ve arayüze YALNIZ sinyalle dokunur.
Tk sürümünde `self.after(0, …)` ile yapılan şey Qt'de sinyal/yuva; farkı,
pencere kapansa bile sinyalin güvenle kuyruğa girmesi.
"""

from __future__ import annotations

import tempfile
import threading

from PySide6.QtCore import QObject, QThread, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QFrame, QGridLayout, QLineEdit,
    QProgressBar, QRadioButton, QWidget,
)

from ...ui.i18n import t
from .. import tokens as T
from .. import widgets as W
from ..logpane import LogPane
from ..style import ui_font
from .base import Sheet


class _Reader(QObject):
    """Arka plan işçisi — çıkarma + CMS okuma. Widget'a asla dokunmaz."""

    progressed = Signal(int, int, str)
    logged = Signal(str)
    done = Signal(object, str)          # (UniverseReadResult | None, ileti)

    def __init__(self, host: str, user: str, password: str, auth: str,
                 targets: list):
        super().__init__()
        self._host, self._user, self._auth = host, user, auth
        self._pwd = password            # yalnız bellekte; kayda hiç düşmez
        self._targets = list(targets)
        self._stop = threading.Event()

    def cancel(self):
        self._stop.set()

    def cancelled(self) -> bool:
        return self._stop.is_set()

    def run(self):
        from ...parser import biar, cms_download as cms

        try:
            # 1) .unx dosyalarını arşivden diske çıkar (SDK dosya YOLU ister)
            tmp = tempfile.mkdtemp(prefix="unxread_")
            paths, order = [], []
            total = len(self._targets)
            for i, u in enumerate(self._targets, start=1):
                if self._stop.is_set():
                    self.done.emit(None, t("cms.stopping"))
                    return
                if not (getattr(u, "archive", "") and getattr(u, "entry", "")):
                    self.logged.emit(f"{t('unidlg.skip')}: {u.name}")
                    continue
                self.progressed.emit(i, total, u.name)
                try:
                    paths.append(biar.extract_universe(u.archive, u.entry, tmp,
                                                       u.name))
                    order.append(u.name)
                except Exception as exc:            # noqa: BLE001
                    self.logged.emit(f"{t('unidlg.extract_fail')} {u.name}: {exc}")
            if not paths:
                self.done.emit(None, t("unidlg.nothing"))
                return
            self.logged.emit(f"{len(paths)} {t('unidlg.extracted')} → {tmp}")

            # 2) CMS oturumuyla oku
            def progress(done_, total_, name):
                self.progressed.emit(done_, total_, name)
                self.logged.emit(f"[{done_}/{total_}] {name}")

            res = cms.read_universes(
                cms=self._host, user=self._user, password=self._pwd,
                auth=self._auth, local_files=paths, progress=progress,
                log=self.logged.emit, cancel=self._stop.is_set)
            # Java tarafı adı dosya adından türetir; gerçek adları geri yaz
            for i, item in enumerate(res.universes):
                if i < len(order):
                    item.name = order[i]
            self.done.emit(res, res.message)
        except Exception as exc:                    # noqa: BLE001
            self.done.emit(None, str(exc))
        finally:
            self._pwd = ""                          # bellekte gereksiz durmasın


class UniverseContentDialog(Sheet):
    """CMS kimlik bilgisi alır, `.unx`'leri çıkarır ve içeriklerini okur.

    Sözleşme Tk sürümüyle aynı: `(parent, defs, on_done, defaults,
    selected=None)`. `defs` arşivdeki tüm universe tanımları, `selected`
    (varsa) listede seçili olan; kapsam pencerede seçilir, varsayılan TÜMÜ.
    """

    def __init__(self, parent, defs, on_done, defaults=None, selected=None):
        super().__init__(parent, title=t("unidlg.title"),
                         subtitle=t("unidlg.header"), icon_name="lock",
                         size=(880, 780))
        self.all_universes = list(defs or [])
        self.selected = selected
        self.on_done = on_done
        self._thread: QThread | None = None
        self._worker: _Reader | None = None

        d = defaults or {}
        # Bu pencerede kartlar arası boşluk bir tık dar: üç kart + kayıt
        # panosu aynı ekrana sığsın.
        self.body.setSpacing(T.px(T.SP.md))

        # --- neden CMS gerekiyor ------------------------------------------
        self.add(W.Banner(t("unidlg.why"), "info"))

        # --- kapsam --------------------------------------------------------
        # Sayaç kart BAŞLIĞINDA: gövdede ayrı bir satır olunca form, kayıt
        # panosunun üstündeki katlanmanın altına düşüyordu.
        self.scope_note = W.label("", "faint")
        scope = W.Card(t("unidlg.scope").strip(), actions=[self.scope_note])
        self.rb_all = QRadioButton(
            f"{t('unidlg.scope_all')}  ({len(self.all_universes)})", scope)
        self.rb_one = QRadioButton(
            (f"{t('unidlg.scope_one')}:  {getattr(selected, 'name', '')}"
             if selected is not None else t("unidlg.scope_none")), scope)
        self.rb_one.setEnabled(selected is not None)
        self._scope_group = QButtonGroup(self)
        self._scope_group.addButton(self.rb_all)
        self._scope_group.addButton(self.rb_one)
        self.rb_all.setChecked(True)
        for rb in (self.rb_all, self.rb_one):
            rb.toggled.connect(self._refresh_scope)
            scope.add(rb)
        self.add(scope)

        # --- bağlantı -------------------------------------------------------
        conn_card = W.Card(t("conn.title"), t("conn.hint"))
        from ...ui import connection as conn
        self._conns = conn.list_all()
        self.conn_box: QComboBox | None = None
        if self._conns:
            # Kayıtlı bağlantı seçilince yalnız PAROLA kalır — her seferinde
            # sunucu/kullanıcı yazdırmak canlıda en çok şikâyet edilen işti.
            pick = W.hbox(gap=T.SP.sm)
            pick.addWidget(W.label(t("conn.pick"), "body"))
            self.conn_box = QComboBox(conn_card)
            self.conn_box.addItems([conn.label(c) for c in self._conns])
            self.conn_box.setCurrentIndex(-1)
            self.conn_box.currentIndexChanged.connect(self._on_conn_pick)
            pick.addWidget(self.conn_box, 1)
            conn_card.add_layout(pick)
            conn_card.add(W.label(t("conn.pass_only"), "faint"))

        # Dört alan İKİ SÜTUNDA. Tek sütunda form, kayıt panosunu da taşıyan
        # pencerede katlanmanın altına düşüyordu: parola kutusunu görmek için
        # kaydırmak gerekiyordu. Çift sütun formu yarı yarıya kısaltır.
        self.e_host = QLineEdit(d.get("host", ""))
        self.e_user = QLineEdit(d.get("user", ""))
        self.e_pass = QLineEdit(d.get("password", ""))
        self.e_pass.setEchoMode(QLineEdit.Password)
        self.cb_auth = QComboBox()
        self.cb_auth.addItems(self._auth_types())
        auth = d.get("auth") or self._auth_types()[0]
        if self.cb_auth.findText(auth) >= 0:
            self.cb_auth.setCurrentText(auth)

        form = QWidget(conn_card)
        grid = QGridLayout(form)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(T.px(T.SP.md))
        grid.setVerticalSpacing(T.px(T.SP.sm))
        pairs = ((t("cms.host"), self.e_host), (t("cms.user"), self.e_user),
                 (t("cms.password"), self.e_pass), (t("cms.auth"), self.cb_auth))
        for i, (text, widget) in enumerate(pairs):
            lb = W.label(text, "body")
            lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            r, c = divmod(i, 2)
            grid.addWidget(lb, r, c * 2)
            grid.addWidget(widget, r, c * 2 + 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        conn_card.add(form)

        self.cb_remember = QCheckBox(t("conn.remember_pass"), conn_card)
        self.cb_remember.setChecked(bool(d.get("password")))
        conn_card.add(self.cb_remember)
        self.add(conn_card)
        self.add_stretch()

        # Açılışta, girilen sunucu/kullanıcıya uyan kayıt seçili görünsün.
        if self._conns:
            cur = next((i for i, c in enumerate(self._conns)
                        if c.get("host") == self.e_host.text()
                        and c.get("user") == self.e_user.text()), -1)
            if cur >= 0 and self.conn_box is not None:
                self.conn_box.blockSignals(True)
                self.conn_box.setCurrentIndex(cur)
                self.conn_box.blockSignals(False)

        # --- ilerleme + iş kaydı (kaydırma alanının DIŞINDA) ---------------
        bottom = QFrame(self)
        bl = W.vbox(bottom, gap=T.SP.sm, margins=(T.SP.lg, 0, T.SP.lg, 0))
        prow = W.hbox(gap=T.SP.md)
        self.bar = QProgressBar(bottom)
        self.bar.setRange(0, 1)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        prow.addWidget(self.bar, 1)
        self.step_label = W.label("", "faint")
        self.step_label.setFont(ui_font("mono"))
        prow.addWidget(self.step_label)
        bl.addLayout(prow)
        self.log = LogPane(parent=bottom)
        # Kısa ekranda forma da yer kalsın diye panonun alt sınırı düşük;
        # büyük pencerede ayraç zaten ona bolca yer veriyor.
        self.log.setMinimumHeight(T.px(110))
        bl.addWidget(self.log, 1)
        self.add_split(bottom, top=560, bottom=175)

        # --- komutlar --------------------------------------------------------
        self.btn_start = self.add_command(
            W.button(t("unidlg.start"), "primary", "", self._start))
        self.btn_stop = self.add_command(
            W.button(t("cms.stop"), "danger", "stop", self._stop_now))
        self.btn_stop.setEnabled(False)
        self.command_stretch()
        self.add_command(W.button(t("common.close"), "", "", self.close))

        self._refresh_scope()

    # ------------------------------------------------------------ yardımcılar
    @staticmethod
    def _auth_types() -> list[str]:
        try:
            from ...parser import cms_download as cms
            return list(cms.AUTH_TYPES)
        except Exception:                           # noqa: BLE001
            return ["secEnterprise", "secLDAP", "secWinAD", "secSAPR3"]

    def _refresh_scope(self, _on: bool = False):
        n = len(self._targets())
        self.scope_note.setText(f"{n} {t('unidlg.selected')}")
        self.set_metric(str(n))

    def _targets(self) -> list:
        """Kapsam seçimine göre okunacak universe listesi."""
        if self.rb_one.isChecked() and self.selected is not None:
            return [self.selected]
        return list(self.all_universes)

    def _on_conn_pick(self, index: int):
        """Kayıtlı bağlantı seçilince alanları doldurur; parola oturumdan gelir."""
        from ...ui import connection as conn

        if index < 0 or index >= len(self._conns):
            return
        c = self._conns[index]
        self.e_host.setText(c.get("host", ""))
        self.e_user.setText(c.get("user", ""))
        self.cb_auth.setCurrentText(c.get("auth") or self._auth_types()[0])
        self.e_pass.setText(conn.password_for(c))
        self.cb_remember.setChecked(conn.has_password(c))
        conn.set_last(c)

    # ------------------------------------------------------------------ akış
    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.isRunning()

    def _start(self):
        from ...parser import cms_download as cms

        if self.running:
            return
        host, user = self.e_host.text().strip(), self.e_user.text().strip()
        if not host or not user:
            self.info(t("cms.need_host_user"))
            return
        ready, why = cms.universe_environment_status()
        if not ready:
            self.error(why)
            return
        targets = self._targets()
        if not targets:
            self.info(t("unidlg.nothing"))
            return

        # Girilen bilgileri kalıcı ayarlara yaz (PAROLA HARİÇ) — bir dahakine
        # tekrar yazılmasın. Parola yalnız kutu işaretliyse oturum belleğinde.
        from ...ui import connection as conn
        c = conn.add(host, user, self.cb_auth.currentText())
        if self.cb_remember.isChecked():
            conn.remember_password(self.e_pass.text(), c)
        else:
            conn.forget_password(c)

        self.btn_start.setEnabled(False)
        self.btn_start.setText(t("unidlg.running"))
        self.btn_stop.setEnabled(True)
        self.bar.setRange(0, max(1, len(targets)))
        self.bar.setValue(0)

        self._worker = _Reader(host, user, self.e_pass.text(),
                               self.cb_auth.currentText(), targets)
        self._thread = QThread(self)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.logged.connect(self._on_log)
        self._worker.progressed.connect(self._on_progress)
        self._worker.done.connect(self._on_done)
        self._thread.start()

    def _stop_now(self):
        if self._worker is not None:
            self._worker.cancel()
        self.btn_stop.setEnabled(False)
        self.btn_start.setText(t("cms.stopping"))
        self.log.write(t("cms.stopping"))

    # -- sinyal yuvaları (hepsi arayüz ipliğinde) --------------------------
    def _on_log(self, text: str):
        self.log.write(text)

    def _on_progress(self, done: int, total: int, name: str):
        self.bar.setRange(0, max(1, total))
        self.bar.setValue(done)
        self.step_label.setText(f"{done}/{total}  {name}")

    def _on_done(self, res, message: str):
        self._finish_thread()
        self.btn_start.setEnabled(True)
        self.btn_start.setText(t("unidlg.start"))
        self.btn_stop.setEnabled(False)
        self.log.write("--- " + (message or ""))
        if res is not None and getattr(res, "ok", False):
            self.bar.setValue(self.bar.maximum())
            if self.on_done:
                self.on_done(res)
            # Tk sürümündeki gibi onaylı bilgi kutusu: iş bitti ve sonuç
            # ana pencereye işlendi, kullanıcı bunu görerek kapatsın.
            if self.isVisible():
                self.info(message or "")
        else:
            if self.isVisible():
                self.error(message or t("unidlg.failed"))

    def _finish_thread(self):
        """İpliği kapatır. İşçi nesnesi BİLEREK tutuluyor: iplik bittikten
        sonra onu silmek başka bir iplikten yıkım demek olurdu; bir sonraki
        başlatma yerine yenisini koyar."""
        th, self._thread = self._thread, None
        if th is not None:
            th.quit()
            th.wait(3000)
            th.deleteLater()

    # ------------------------------------------------------------------ kapat
    def done(self, result: int):
        """Kapatmak işi DURDURUR (Tk sürümüyle aynı) ama pencereyi SİLMEZ.

        `done()` hem Esc'ten hem pencere düğmesinden hem Kapat'tan geçer; tek
        nokta burası. Nesne yaşamaya devam ettiği için arka plandaki işçinin
        sinyali güvenle boşa düşer — silinmiş bir widget'a dokunma riski yok.
        """
        if self._worker is not None:
            self._worker.cancel()
        super().done(result)

    def restyle(self):
        super().restyle()
        self.log.restyle()
