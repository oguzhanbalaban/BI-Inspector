"""LCMBIAR / WID içerik görüntüleyici-düzenleyici.

Bir .lcmbiar (veya .biar/.wid) arşivinin içindeki akışları listeler; seçileni
dışa aktarmayı ve arşivden ÇIKARMAYI (silip yeniden paketleme) sağlar. Amaç:
büyük bir arşivden istenmeyen raporları ayıklayıp daha küçük bir arşiv üretmek.

Not: Arşiv İÇERİĞİ (rapor tanımı) DÜZENLENMEZ — WebI belge biçimi SAP'ye özgü
ikili bir yapıdır ve elle değiştirmek raporu bozar. Bu yüzden burada yalnızca
güvenli işlemler var: listeleme, inceleme, dışa çıkarma, arşivden çıkarma.

TK SÜRÜMÜNDEN FARKLAR (hepsi eklemedir, hiçbir özellik düşmedi):

* Tarama/çıkarma/paketleme ARKA İPLİKTE, ilerleme çubuğu ve çalışan bir
  Durdur ile. 134 MB'lık bir arşivde Tk sürümü pencereyi donduruyordu.
* Seçili akışın İÇERİĞİ görülebiliyor: iç arşivlerin akış listesi, WebI
  belgelerinin özeti (sekme/sorgu/nesne), XML ve properties akışlarının metni.
* Liste `DataTable`: sıralanabilir, süzülebilir, kopyalanabilir, CSV'ye
  aktarılabilir.
* Paketleme yarıda durdurulursa geçici dosya silinir, ÖZGÜN ARŞİVE
  DOKUNULMAZ. Tk sürümünde durdurma yoktu.
"""

from __future__ import annotations

import io
import os
import shutil
import zipfile
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QObject, QThread, Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog, QLineEdit, QPlainTextEdit, QProgressBar, QWidget,
)

from ...ui import i18n
from ...ui.i18n import t
from .. import tokens as T
from .. import widgets as W
from ..style import mono_font
from ..table import Column, DataTable
from .base import Sheet, error as show_error, info as show_info

# Yeni metinler — ortak tabloya `dlg2.` önekiyle eklenir, var olan anahtar
# ezilmez (bkz. i18n.register).
i18n.register({
    "dlg2.ed.col_name": {"tr": "Ad", "en": "Name"},
    "dlg2.ed.detail": {"tr": "Seçili akış", "en": "Selected stream"},
    "dlg2.ed.detail_hint": {
        "tr": "Bir satır seçin — iç arşivlerin listesi, WebI belgelerinin özeti "
              "ve metin akışları burada açılır.",
        "en": "Pick a row — inner archive listings, WebI document summaries and "
              "text streams open here."},
    "dlg2.ed.inner_entries": {"tr": "iç akış", "en": "inner streams"},
    "dlg2.ed.binary": {"tr": "İkili içerik — önizlenemez. İlk baytlar:",
                       "en": "Binary content — no preview. First bytes:"},
    "dlg2.ed.open": {"tr": "Arşiv Aç…", "en": "Open Archive…"},
    "dlg2.ed.scanning": {"tr": "Arşiv taranıyor…", "en": "Scanning archive…"},
    "dlg2.ed.none": {"tr": "Açık arşiv yok", "en": "No archive open"},
    "dlg2.ed.none_hint": {
        "tr": "Bir .lcmbiar / .biar / .wid dosyası açın; içindeki akışlar "
              "burada listelenir.",
        "en": "Open a .lcmbiar / .biar / .wid file and its streams are listed "
              "here."},
    "dlg2.ed.webi_tabs": {"tr": "Rapor sekmeleri", "en": "Report tabs"},
    "dlg2.ed.webi_queries": {"tr": "Sorgular", "en": "Queries"},
    "dlg2.ed.webi_objects": {"tr": "Nesneler", "en": "Objects"},
    "dlg2.ed.webi_universes": {"tr": "Universe", "en": "Universes"},
    "dlg2.ed.busy": {"tr": "Bir iş sürüyor — bitmesini bekleyin.",
                     "en": "A task is running — wait for it to finish."},
    "dlg2.ed.selected_n": {"tr": "{0} seçili", "en": "{0} selected"},
    "dlg2.ed.cancelled": {"tr": "Durduruldu — arşive dokunulmadı.",
                          "en": "Stopped — the archive was left untouched."},
    "dlg2.ed.export_csv": {"tr": "Listeyi CSV'ye aktar",
                           "en": "Export the list to CSV"},
})

def _filters() -> str:
    """Dosya seçici süzgeci — dil değişebildiği için çağrı anında kurulur."""
    return ("LCMBIAR / BIAR / WID (*.lcmbiar *.biar *.wid);;"
            + t("dlg.all_files") + " (*.*)")


@dataclass
class _Entry:
    """Arşivdeki tek bir akış."""
    entry: str          # arşiv içi tam yol
    name: str           # yalnız dosya adı
    kind: str
    size: int


# ---------------------------------------------------------------- iş parçası
class _Job(QObject):
    """Tek bir arka plan işi. Arayüze YALNIZ sinyalle dokunur."""

    progressed = Signal(int, int, str)
    done = Signal(object, str)          # (sonuç | None, hata metni)

    def __init__(self, fn: Callable):
        super().__init__()
        self._fn = fn
        self._stop = False

    def cancel(self):
        self._stop = True

    def _cancelled(self) -> bool:
        return self._stop

    def run(self):
        try:
            out = self._fn(self.progressed.emit, self._cancelled)
            self.done.emit(out, "")
        except Exception as exc:                    # noqa: BLE001
            self.done.emit(None, str(exc))


# ------------------------------------------------------------------ işlemler
# Hepsi arka iplikte çalışır: yalnız düz veri alır, yalnız düz veri döndürür.
def _scan_job(path: str):
    """Arşivi tarar → (satırlar, webi sayısı, arşiv boyutu).

    Her akışın baytları OKUNUR; sınıflandırma için şart: bazı .wid akışları
    ZIP başlığından önce sıfır dolgu taşır, uzantıya ya da ilk baytlara bakmak
    yanlış sonuç verir (bkz. parser/wid.is_wid_bytes). Tk sürümü de tam okuma
    yapıyordu — fark, bunun artık durdurulabilir olması.
    """
    def run(report, cancelled):
        from ...parser import wid as wid_parser

        rows: list[_Entry] = []
        wid_count = 0
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if not n.endswith("/")]
            total = len(names)
            for i, n in enumerate(names, start=1):
                if cancelled():
                    break
                report(i, total, n)
                try:
                    blob = z.read(n)
                except Exception:        # noqa: BLE001
                    continue
                kind = t("ed.kind_other")
                if wid_parser.is_wid_bytes(blob):
                    kind = t("ed.kind_webi")
                    wid_count += 1
                elif zipfile.is_zipfile(io.BytesIO(blob)):
                    kind = t("ed.kind_inner")
                elif n.endswith(".xml"):
                    kind = t("ed.kind_xml")
                elif n.endswith(".properties"):
                    kind = t("ed.kind_props")
                rows.append(_Entry(entry=n, name=os.path.basename(n) or n,
                                   kind=kind, size=len(blob)))
        return rows, wid_count, os.path.getsize(path)
    return run


def _extract_job(path: str, entries: list[str], outdir: str):
    def run(report, cancelled):
        n = 0
        with zipfile.ZipFile(path) as z:
            total = len(entries)
            for i, entry in enumerate(entries, start=1):
                if cancelled():
                    break
                report(i, total, entry)
                data = z.read(entry)
                name = os.path.basename(entry) or entry.replace("/", "_")
                with open(os.path.join(outdir, name), "wb") as f:
                    f.write(data)
                n += 1
        return n
    return run


def _remove_job(path: str, entries: set[str]):
    """Seçilenleri atarak arşivi yeniden paketler; özgün dosyayı .bak yapar."""
    def run(report, cancelled):
        tmp = path + ".tmp"
        try:
            with zipfile.ZipFile(path) as src, \
                 zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as dst:
                names = src.namelist()
                total = len(names)
                for i, n in enumerate(names, start=1):
                    if cancelled():
                        raise InterruptedError(t("dlg2.ed.cancelled"))
                    report(i, total, n)
                    if n in entries:
                        continue
                    dst.writestr(src.getinfo(n), src.read(n))
            shutil.copy2(path, path + ".bak")
            os.replace(tmp, path)
        except BaseException:
            # Yarım kalan paket ASLA özgün arşivin yerine geçmez.
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
        return len(entries)
    return run


def _peek_job(path: str, entry: str, kind: str):
    """Seçili akışın içeriğini okunur metne çevirir."""
    def run(report, cancelled):
        report(1, 1, entry)
        with zipfile.ZipFile(path) as z:
            blob = z.read(entry)
        if cancelled():
            return ""
        head = f"{entry}\n{len(blob):,}".replace(",", " ") + "\n\n"

        # 1) WebI belgesi → özet (sekme / sorgu / nesne / universe)
        if kind == t("ed.kind_webi"):
            try:
                from ...parser import wid as wid_parser
                rep = wid_parser.parse_wid_bytes(
                    blob, report_name=os.path.splitext(
                        os.path.basename(entry))[0])
                lines = [
                    f"{t('dlg2.ed.webi_universes'):22s}: "
                    + (", ".join(rep.universes) or "—"),
                    f"{t('dlg2.ed.webi_queries'):22s}: {len(rep.queries)}",
                    f"{t('dlg2.ed.webi_objects'):22s}: {len(rep.all_objects)}",
                    f"{t('dlg2.ed.webi_tabs'):22s}: "
                    + (", ".join(rep.report_tabs) or "—"),
                ]
                if rep.error:
                    lines.append(f"{t('common.error'):22s}: {rep.error}")
                for q in rep.queries:
                    lines.append("")
                    lines.append(f"· {q.name or '—'}  [{q.universe or '—'}]")
                    for o in q.objects[:200]:
                        lines.append(f"    {o.name}")
                return head + "\n".join(lines)
            except Exception as exc:                # noqa: BLE001
                return head + f"{t('ed.read_failed')} {exc}"

        # 2) İç arşiv → akış listesi
        if kind == t("ed.kind_inner"):
            try:
                with zipfile.ZipFile(io.BytesIO(blob)) as inner:
                    infos = inner.infolist()
                    lines = [f"{len(infos)} {t('dlg2.ed.inner_entries')}", ""]
                    for zi in infos:
                        size = f"{zi.file_size:,}".replace(",", " ")
                        lines.append(f"{size:>14s}  {zi.filename}")
                return head + "\n".join(lines)
            except Exception as exc:                # noqa: BLE001
                return head + f"{t('ed.read_failed')} {exc}"

        # 3) Metin akışı → ilk 64 KB
        if kind in (t("ed.kind_xml"), t("ed.kind_props")):
            text = blob[:65536].decode("utf-8", "replace")
            if len(blob) > 65536:
                text += "\n…"
            return head + text

        # 4) Diğer → ilk baytların onaltılık dökümü
        sample = blob[:256]
        rows = []
        for off in range(0, len(sample), 16):
            chunk = sample[off:off + 16]
            hexs = " ".join(f"{b:02X}" for b in chunk)
            text = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
            rows.append(f"{off:08X}  {hexs:<47s}  {text}")
        return head + t("dlg2.ed.binary") + "\n" + "\n".join(rows)
    return run


# -------------------------------------------------------------------- pencere
class LcmbiarEditor(Sheet):
    """Arşiv içeriğini listeler, inceler, dışa aktarır ve arşivden çıkarır."""

    def __init__(self, parent=None, path: str = "", app=None):
        super().__init__(parent, title=t("ed.title"), icon_name="package",
                         size=(1020, 720))
        self.path = ""
        self.app = app                  # Tk sürümüyle uyum: çağıran uygulama
        self.entries: list[_Entry] = []
        self._thread: QThread | None = None
        self._job: _Job | None = None
        self._quiet = False
        self._cancel_asked = False
        self._on_ok = None
        self._fail = ""

        # --- özet satırı ---------------------------------------------------
        self.info_label = W.label(t("dlg2.ed.none"), "muted", wrap=True)
        self.add(self.info_label)

        # --- süzme ------------------------------------------------------
        tools = W.hbox(gap=T.SP.sm)
        self.search = QLineEdit(self)
        self.search.setPlaceholderText(t("common.search"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._on_search)
        tools.addWidget(self.search, 1)
        tools.addWidget(W.icon_button("export", t("dlg2.ed.export_csv"),
                                      self._export_csv))
        tools.addWidget(W.icon_button("refresh", t("common.refresh"),
                                      self._reload))
        self.add_layout(tools)

        # --- liste ---------------------------------------------------------
        self.table = DataTable([
            Column("kind", t("ed.col_kind"), 130),
            Column("name", t("dlg2.ed.col_name"), 260),
            Column("size", t("ed.col_size"), 110, align="right", mono=True),
            Column("entry", t("ed.col_entry"), 420, stretch=True, mono=True),
        ], parent=self)
        # Kısa pencerede tablo kaybolmasın ama formu da ezmesin: küçük bir alt
        # sınır + esneme. Pencere uzunken tabloya tüm boşluk gider, kısayken
        # dış kaydırma devreye girer.
        self.table.setMinimumHeight(T.px(170))
        # Varsayılan sıralama arşiv içi yola göre: aynı klasördeki akışlar
        # yan yana dursun.
        self.table.sortByColumn(3, Qt.AscendingOrder)
        self.table.selection_changed.connect(self._on_pick)
        self.table.row_activated.connect(lambda _r: self._peek())
        self.body.addWidget(self.table, 1)

        # --- seçili akışın içeriği -----------------------------------------
        detail = W.Card(t("dlg2.ed.detail"), t("dlg2.ed.detail_hint"))
        self.preview = QPlainTextEdit(detail)
        self.preview.setObjectName("Mono")
        self.preview.setFont(mono_font())
        self.preview.setReadOnly(True)
        self.preview.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.preview.setMinimumHeight(T.px(120))
        detail.add(self.preview)
        self.add(detail)

        # --- ilerleme (komut çubuğunun hemen üstünde, kaydırılmaz) ---------
        prog = QWidget(self)
        pl = W.hbox(prog, gap=T.SP.md, margins=(T.SP.lg, 0, T.SP.lg, T.SP.sm))
        self.bar = QProgressBar(prog)
        self.bar.setRange(0, 1)
        self.bar.setTextVisible(False)
        self.bar.setVisible(False)
        pl.addWidget(self.bar, 1)
        self.step_label = W.label("", "faint")
        pl.addWidget(self.step_label)
        self.middle.addWidget(prog)

        # --- komutlar --------------------------------------------------------
        self.add_command(W.button(t("dlg2.ed.open"), "", "folder_open",
                                  self._pick_archive))
        self.btn_extract = self.add_command(
            W.button(t("ed.extract"), "primary", "export", self._extract))
        self.btn_remove = self.add_command(
            W.button(t("ed.remove"), "danger", "trash", self._remove))
        self.btn_stop = self.add_command(
            W.button(t("cms.stop"), "danger", "stop", self._stop_now))
        self.btn_stop.setEnabled(False)
        self.command_stretch()
        self.add_command(W.button(t("common.close"), "", "", self.close))

        self._set_actions_enabled(False)
        if path:
            self.load(path)

    # ------------------------------------------------------------------ açma
    def load(self, path: str):
        """Arşivi açar ve taramayı arka iplikte başlatır."""
        if not zipfile.is_zipfile(path):
            self.error(t("ed.not_zip"))
            return
        self.path = path
        self.setWindowTitle(t("ed.title") + " — " + os.path.basename(path))
        self.title_label.setText(os.path.basename(path))
        self.set_subtitle(path)
        self._reload()

    def _pick_archive(self):
        if self._busy():
            return
        p, _ = QFileDialog.getOpenFileName(self, t("ed.pick"),
                                           os.path.dirname(self.path or ""),
                                           _filters())
        if p:
            self.load(p)

    def _reload(self):
        if not self.path or self._busy():
            return
        self.info_label.setText(t("dlg2.ed.scanning"))
        self.table.set_rows([])
        self.preview.clear()
        self._start(_scan_job(self.path), self._scan_done)

    def _scan_done(self, out):
        rows, wid_count, archive_size = out
        self.entries = rows
        self.table.set_rows(rows)
        size = f"{archive_size:,}".replace(",", " ")
        text = (f"{len(rows)} {t('ed.items')} · {wid_count} "
                f"{t('ed.webi_reports')} · {size}")
        if wid_count == 0:
            text += "   " + t("ed.inner_hint")
        self.info_label.setText(text)
        self.set_metric(str(len(rows)))
        self._set_actions_enabled(True)

    # ------------------------------------------------------------- seçim
    def _selected(self) -> list[str]:
        return [r.entry for r in self.table.selected_rows() if r is not None]

    def _on_search(self, term: str):
        self.table.set_term(term)
        self.set_metric(f"{self.table.visible_count()}")

    def _on_pick(self, _row):
        n = len(self._selected())
        self.step_label.setText(t("dlg2.ed.selected_n", n) if n else "")
        self._peek()

    def _peek(self):
        """Seçili akışın içeriğini gösterir — okuma arka iplikte.

        Sessizce vazgeçer: tarama sürerken her seçim değişiminde uyarı
        balonu çıkarmak gürültü olurdu.
        """
        row = self.table.current_row()
        if row is None or not self.path:
            return
        if self._thread is not None and self._thread.isRunning():
            return
        self._start(_peek_job(self.path, row.entry, row.kind),
                    self.preview.setPlainText, quiet=True)

    def _export_csv(self):
        if not self.entries:
            self.info(t("ed.select_first"))
            return
        p, _ = QFileDialog.getSaveFileName(
            self, t("dlg2.ed.export_csv"),
            os.path.splitext(os.path.basename(self.path or "arsiv"))[0] + ".csv",
            "CSV (*.csv)")
        if p:
            n = self.table.export_csv(p)
            self.toast(f"{n} {t('ed.items')}")

    # ---------------------------------------------------------------- işlemler
    def _extract(self):
        sel = self._selected()
        if not sel:
            self.info(t("ed.select_first"))
            return
        outdir = QFileDialog.getExistingDirectory(self, t("ed.pick_outdir"))
        if not outdir:
            return
        self._start(_extract_job(self.path, sel, outdir),
                    lambda n: show_info(
                        self, f"{n} {t('ed.extracted')}\n{outdir}",
                        t("ed.title")),
                    fail=t("ed.extract_failed"))

    def _remove(self):
        sel = set(self._selected())
        if not sel:
            self.info(t("ed.select_remove"))
            return
        if not self.ask(f"{len(sel)} {t('ed.remove_confirm')}", danger=True):
            return
        self._start(_remove_job(self.path, sel), self._remove_done,
                    fail=t("ed.remove_failed"))

    def _remove_done(self, n: int):
        show_info(self, f"{n} {t('ed.removed')} "
                        f"{os.path.basename(self.path)}.bak", t("ed.title"))
        self._reload()

    # ------------------------------------------------------------------- iş
    def _busy(self) -> bool:
        if self._thread is not None and self._thread.isRunning():
            self.toast(t("dlg2.ed.busy"), "warn")
            return True
        return False

    def _set_actions_enabled(self, on: bool):
        self.btn_extract.setEnabled(on)
        self.btn_remove.setEnabled(on)

    def _start(self, fn, on_ok, fail: str = "", quiet: bool = False):
        """İşi arka iplikte başlatır; bitince `on_ok(sonuç)` çağrılır.

        `quiet` yalnız önizleme için: ilerleme çubuğunu ve düğme kilidini
        kıpırdatmaz, hatayı kutuyla değil önizleme panosunda gösterir.
        """
        if self._thread is not None and self._thread.isRunning():
            return
        self._quiet, self._cancel_asked = quiet, False
        # Geri çağrılar NESNEDE saklanıyor, sinyale lambda ile bağlanmıyor:
        # PySide6'da bir sinyali serbest bir lambda'ya bağlamak alıcıyı
        # GÖNDERENİN ipliğine bağlar; yuva işçi ipliğinde çalışır ve widget'a
        # dokunduğu an süreç çöker (ölçüldü: segfault). Bağlı yöntem, alıcı
        # arayüz ipliğinde olduğu için kuyruğa girer.
        self._on_ok, self._fail = on_ok, fail
        self._job = _Job(fn)
        self._thread = QThread(self)
        self._job.moveToThread(self._thread)
        self._thread.started.connect(self._job.run)
        self._job.done.connect(self._on_job_done)
        if not quiet:
            self._job.progressed.connect(self._on_progress)
            self.bar.setVisible(True)
            self.btn_stop.setEnabled(True)
            self._set_actions_enabled(False)
        self._thread.start()

    def _on_progress(self, done: int, total: int, name: str):
        self.bar.setRange(0, max(1, total))
        self.bar.setValue(done)
        self.step_label.setText(f"{done}/{total}  {os.path.basename(name)}")

    def _on_job_done(self, out, err: str):
        on_ok, fail = self._on_ok, self._fail
        th, self._thread = self._thread, None
        if th is not None:
            th.quit()
            th.wait(3000)
            th.deleteLater()
        quiet, cancelled = self._quiet, self._cancel_asked
        if not quiet:
            self.bar.setVisible(False)
            self.btn_stop.setEnabled(False)
            self.step_label.setText("")
            self._set_actions_enabled(bool(self.path))
        if err:
            if quiet:
                self.preview.setPlainText(t("ed.read_failed") + "\n" + err)
            elif cancelled:
                self.toast(t("dlg2.ed.cancelled"), "warn")
            elif self.isVisible():
                show_error(self, (fail or t("ed.read_failed")) + "\n" + err,
                           t("ed.title"))
            return
        if out is not None:
            on_ok(out)

    def _stop_now(self):
        if self._job is not None:
            self._job.cancel()
        self._cancel_asked = True
        self.btn_stop.setEnabled(False)
        self.step_label.setText(t("cms.stopping"))

    # ------------------------------------------------------------------ kapat
    def done(self, result: int):
        if self._job is not None:
            self._job.cancel()
        super().done(result)

    # ------------------------------------------------------------------ açma
    @staticmethod
    def open(parent, path: str = "", app=None):     # noqa: A003 - QDialog.open
        """Dosya seçtirir (yol verilmediyse) ve pencereyi KİPSİZ açar.

        Kipsiz: büyük bir arşiv taranırken kullanıcı ana pencerede çalışmaya
        devam edebilsin diye. Tk sürümü de Toplevel'di.
        """
        if not path:
            path, _ = QFileDialog.getOpenFileName(parent, t("ed.pick"), "",
                                                  _filters())
        if not path:
            return None
        if not zipfile.is_zipfile(path):
            show_error(parent, t("ed.not_zip"), t("ed.title"))
            return None
        dlg = LcmbiarEditor(parent, path, app)
        dlg.show()
        return dlg


def open_editor(parent, app=None):
    """Tk `lcmbiar_editor.open_editor` ile aynı imza."""
    return LcmbiarEditor.open(parent, "", app)
