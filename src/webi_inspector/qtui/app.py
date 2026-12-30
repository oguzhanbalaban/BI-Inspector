"""Qt arayüzünün denetleyicisi — menüler, proje işleri, dışa aktarımlar.

Sayfalar ne yapacaklarını bilir, NEREDEN veri geleceğini bilmez. Bu modül
aradaki tek bağ: analizi çalıştırır, sonucu bütün sayfalara dağıtır,
dosya diyaloglarını açar, menüyü ve komut paletini kurar.

Tk sürümünün `WebiInspectorApp` sınıfındaki her menü öğesi burada da var;
hiçbir özellik düşmedi. Değişen tek şey, sayfaların artık ekranı nasıl
paylaştığı.
"""

from __future__ import annotations

import os
import sys
import traceback
from typing import Callable

from PySide6.QtCore import QObject, QThread, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QInputDialog, QMenu, QMessageBox,
)

from . import style
from . import tokens as T
from .dialogs import base as dlg
from .pages.analysis import AnalysisPage
from .pages.cms import CmsPage
from .pages.connection import ConnectionPage
from .pages.datafoundation import DataFoundationPage
from .pages.home import HomePage
from .pages.impact import ImpactPage
from .pages.notes import NotesPage
from .pages.purge import PurgePage
from .pages.restore import RestorePage
from .pages.schema import SchemaPage
from .pages.universes import UniversesPage
from .shell import Shell
from ..parser import analyze_path
from ..parser.models import AnalysisResult
from ..ui.i18n import LANGUAGES, get_language, set_language, t

UNI_FORMAT = "webi-inspector-universes"
RECENT_KEY = "recent_projects"
RECENT_MAX = 8


# ------------------------------------------------------------------ analiz
class _AnalyzeWorker(QObject):
    """Arşivi arka planda çözümler."""

    progressed = Signal(int, int)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, path: str):
        super().__init__()
        self.path = path

    def run(self):
        try:
            res = analyze_path(
                self.path,
                progress=lambda d, tot: self.progressed.emit(int(d), int(tot)))
        except Exception as exc:                        # noqa: BLE001
            self.failed.emit(f"{exc}")
            return
        self.done.emit(res)


# --------------------------------------------------------------- ana pencere
class MainWindow(Shell):
    """Kenar çubuğu + sayfalar + menü."""

    NAV = (
        ("nav.group_work", (
            ("home", "nav.home", "home"),
            ("analysis", "nav.analysis", "table"),
            ("universes", "nav.universes", "layers"),
            ("schema", "nav.schema", "schema"),
            ("foundation", "nav.foundation", "foundation"),
            ("impact", "nav.impact", "impact"),
            ("notes", "nav.notes", "note"),
        )),
        ("nav.group_cms", (
            ("connection", "nav.connection", "plug"),
            ("cms", "nav.cms", "download"),
            ("restore", "nav.restore", "upload"),
            ("purge", "nav.purge", "trash"),
        )),
    )

    def __init__(self):
        super().__init__([(t(g), [(k, t(lbl), ic) for k, lbl, ic in items])
                          for g, items in self.NAV])
        self.result: AnalysisResult | None = None
        self.project_path: str | None = None
        self._thread: QThread | None = None
        self._worker: _AnalyzeWorker | None = None

        self._build_pages()
        self._build_menus()
        self._build_palette()

        self.status.theme_changed.connect(self._set_theme)
        self.status.scale_changed.connect(self._set_scale)
        self.status.density_changed.connect(self._set_density)
        self.status.language_changed.connect(self._set_language)

        self.show_page("home")
        self.status.set_status(t("status.ready"))
        self._refresh_home()

    # ================================================================ sayfalar
    def _build_pages(self):
        self.p_home = self.add_page("home", HomePage({
            "analysis": lambda: self.show_page("analysis"),
            "import": self.pick_file,
            "cms": lambda: self.show_page("cms"),
            "universes": lambda: self.show_page("universes"),
            "impact": lambda: self.show_page("impact"),
            "notes": lambda: self.show_page("notes"),
            "restore": lambda: self.show_page("restore"),
            "newproj": self.project_new,
            "openproj": self.project_open,
            "recent_clear": self.recent_clear,
        }))
        self.p_analysis = self.add_page("analysis", AnalysisPage(
            on_status=self.set_status, on_export=self._export))
        self.p_analysis.source.setText("")
        self.p_analysis.btn_pick_file.clicked.connect(self.pick_file)
        self.p_analysis.btn_pick_folder.clicked.connect(self.pick_folder)
        self.p_analysis.btn_analyze.clicked.connect(self.analyze)
        self.p_analysis.btn_reset.clicked.connect(self.reset)
        self.p_analysis.source.returnPressed.connect(self.analyze)
        self.p_analysis.restore_source_visibility()

        self.p_universes = self.add_page("universes", UniversesPage(
            on_status=self.set_status,
            on_read_content=self.read_universe_content,
            on_export_wiuni=self.universes_export,
            on_import_wiuni=self.universes_import,
            on_export_csv=lambda: self._export("uni_csv")))
        self.p_schema = self.add_page("schema", SchemaPage(
            on_status=self.set_status,
            on_export_universes=self.universes_export,
            on_import_universes=self.universes_import))
        self.p_foundation = self.add_page("foundation", DataFoundationPage(
            on_status=self.set_status))
        self.p_impact = self.add_page("impact", ImpactPage(
            on_status=self.set_status))
        self.p_notes = self.add_page("notes", NotesPage())

        self.p_conn = self.add_page("connection", ConnectionPage(
            on_status=self.set_status))
        self.p_cms = self.add_page("cms", CmsPage(
            on_status=self.set_status,
            get_connection=lambda: {}))
        self.p_cms.analyzed.connect(self._analyze_folder)
        self.p_conn.changed.connect(self._push_connection)
        self.p_restore = self.add_page("restore", RestorePage(
            on_status=self.set_status))
        self.p_purge = self.add_page("purge", PurgePage(
            on_status=self.set_status))

    def _push_connection(self):
        """Bağlantı sayfasında kaydedilen bilgileri CMS sihirbazına taşır."""
        values = getattr(self.p_conn, "values", lambda: {})()
        if values:
            self.p_cms.apply_connection(values)
            self.p_purge.apply_connection(values)

    # ================================================================= menüler
    def _build_menus(self):
        bar = self.menuBar()

        # --------------------------------------------------------- Dosya
        m = bar.addMenu(t("menu.file"))
        self._act(m, t("menu.file.new"), self.project_new, "Ctrl+N")
        m.addSeparator()
        self._act(m, t("menu.file.import_file"), self.pick_file)
        self._act(m, t("menu.file.import_folder"), self.pick_folder)
        self._act(m, t("toolbar.analyze"), self.analyze, "F5")
        m.addSeparator()
        self._act(m, t("menu.file.export_xlsx"), lambda: self._export("xlsx"))
        self._act(m, t("menu.file.export_csv"), lambda: self._export("csv"))
        self._act(m, t("menu.file.export_dict"), lambda: self._export("dict"))
        self._act(m, t("menu.file.export_migration"),
                  lambda: self._export("migration"))
        self._act(m, t("menu.file.export_uni"), self.universes_export)
        self._act(m, t("menu.file.import_uni"), self.universes_import)
        m.addSeparator()
        self._act(m, t("menu.file.cms"), lambda: self.show_page("cms"))
        self._act(m, t("page.restore"), lambda: self.show_page("restore"))
        self._act(m, t("purge.title"), lambda: self.show_page("purge"))
        m.addSeparator()
        self._act(m, t("menu.file.save"), self.project_save, "Ctrl+S")
        self._act(m, t("menu.file.save_as"), self.project_save_as,
                  "Ctrl+Shift+S")
        self._act(m, t("menu.file.open"), self.project_open, "Ctrl+O")
        self.m_recent = QMenu(t("menu.file.recent"), self)
        m.addMenu(self.m_recent)
        self._refresh_recent_menu()
        m.addSeparator()
        self._act(m, t("menu.file.store"), self.store_save)
        m.addSeparator()
        self._act(m, t("menu.file.exit"), self.close, "Ctrl+Q")

        # ---------------------------------------------------------- Düzen
        m = bar.addMenu(t("menu.edit"))
        self._act(m, t("menu.edit.lcmbiar"), self.edit_lcmbiar)
        self._act(m, t("menu.edit.rename"), self.rename_file)
        m.addSeparator()
        self._act(m, t("palette.title"),
                  lambda: self.palette_box.popup(self), "Ctrl+K")

        # -------------------------------------------------------- Görünüm
        m = bar.addMenu(t("menu.view"))
        for key, label_key, _icon in [i for _g, items in self.NAV
                                      for i in items]:
            self._act(m, t(label_key), lambda k=key: self.show_page(k))
        m.addSeparator()
        sub = QMenu(t("menu.view.subpages"), self)
        for key, label_key in (("objects", "menu.view.objects"),
                               ("tree", "menu.view.tree"),
                               ("universe", "menu.view.universe")):
            self._act(sub, t(label_key),
                      lambda k=key: self._show_subpage(k))
        m.addMenu(sub)
        m.addSeparator()

        zoom = QMenu(t("view.scale"), self)
        self._act(zoom, t("view.zoom_in"), lambda: self._zoom(1), "Ctrl+=")
        self._act(zoom, t("view.zoom_out"), lambda: self._zoom(-1), "Ctrl+-")
        self._act(zoom, t("view.zoom_reset"), lambda: self._set_scale(1.0),
                  "Ctrl+0")
        m.addMenu(zoom)

        dens = QMenu(t("view.density"), self)
        self.density_group = QActionGroup(self)
        for key, label_key in (("compact", "view.dense"), ("cozy", "view.cozy"),
                               ("comfy", "view.roomy")):
            a = self._act(dens, t(label_key), lambda k=key: self._set_density(k))
            a.setCheckable(True)
            a.setChecked(T.density() == key)
            self.density_group.addAction(a)
        m.addMenu(dens)
        a = self._act(m, t("view.theme"), self._toggle_theme, "Ctrl+Shift+D")
        a.setCheckable(True)
        a.setChecked(T.palette().dark)
        self.act_theme = a

        # -------------------------------------------------------- Ayarlar
        m = bar.addMenu(t("menu.settings"))
        self._act(m, t("menu.settings.paths"), self.open_settings)
        m.addSeparator()
        lang = QMenu(t("menu.settings.language"), self)
        self.lang_group = QActionGroup(self)
        for code, label_text in LANGUAGES:
            a = self._act(lang, label_text,
                          lambda c=code: self._set_language(c))
            a.setCheckable(True)
            a.setChecked(code == get_language())
            self.lang_group.addAction(a)
        m.addMenu(lang)
        m.addSeparator()
        self._act(m, t("menu.settings.unimap"), self.open_unimap)
        self._act(m, t("menu.settings.env"), self.show_env_info)

        # --------------------------------------------------------- Yardım
        m = bar.addMenu(t("menu.help"))
        self._act(m, t("menu.help.about"), self.show_about)

    def _act(self, menu: QMenu, text: str, slot: Callable,
             shortcut: str = "") -> QAction:
        a = QAction(text, self)
        a.triggered.connect(lambda _checked=False, fn=slot: fn())
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
            a.setShortcutContext(Qt.ApplicationShortcut)
        menu.addAction(a)
        return a

    def _build_palette(self):
        """Ctrl+K — sayfalar ve sık kullanılan komutlar."""
        entries: list[tuple[str, str, str]] = []
        for group, items in self.NAV:
            for key, label_key, icon_name in items:
                entries.append((key, t(label_key), icon_name))
        actions: dict[str, Callable] = {}
        for ident, text, icon_name, fn in (
                ("cmd.analyze", t("toolbar.analyze"), "play", self.analyze),
                ("cmd.pick_file", t("menu.file.import_file"), "file",
                 self.pick_file),
                ("cmd.pick_folder", t("menu.file.import_folder"), "folder",
                 self.pick_folder),
                ("cmd.xlsx", t("menu.file.export_xlsx"), "export",
                 lambda: self._export("xlsx")),
                ("cmd.csv", t("menu.file.export_csv"), "export",
                 lambda: self._export("csv")),
                ("cmd.dict", t("menu.file.export_dict"), "file",
                 lambda: self._export("dict")),
                ("cmd.migration", t("menu.file.export_migration"), "shuffle",
                 lambda: self._export("migration")),
                ("cmd.save", t("menu.file.save"), "save", self.project_save),
                ("cmd.open", t("menu.file.open"), "folder_open",
                 self.project_open),
                ("cmd.new", t("menu.file.new"), "folder_new",
                 self.project_new),
                ("cmd.store", t("menu.file.store"), "database",
                 self.store_save),
                ("cmd.lcmbiar", t("menu.edit.lcmbiar"), "package",
                 self.edit_lcmbiar),
                ("cmd.rename", t("menu.edit.rename"), "file",
                 self.rename_file),
                ("cmd.settings", t("menu.settings.paths"), "settings",
                 self.open_settings),
                ("cmd.unimap", t("menu.settings.unimap"), "shuffle",
                 self.open_unimap),
                ("cmd.env", t("menu.settings.env"), "info",
                 self.show_env_info),
                ("cmd.theme", t("view.theme"), "contrast",
                 self._toggle_theme),
                ("cmd.plan", t("cms.plan_only"), "list_check",
                 lambda: (self.show_page("cms"), self.p_cms.plan_only())),
        ):
            entries.append((ident, text, icon_name))
            actions[ident] = fn
        self.load_palette(entries, actions)

    # ============================================================== durum
    def set_status(self, text: str, done: int | None = None,
                   total: int | None = None):
        self.status.set_status(text)
        self.status.set_progress(done, total)

    def _show_subpage(self, key: str):
        self.show_page("analysis")
        self.p_analysis.show_subpage(key)

    # ============================================================ görünüm
    def _apply_look(self):
        app = QApplication.instance()
        style.apply(app)
        self.restyle()
        from ..parser import settings as st
        data = st.load()
        data["ui_theme"] = T.palette().name
        data["ui_scale"] = f"{T.scale():.2f}"
        data["ui_density"] = T.density()
        st.save(data)

    def _set_theme(self, name: str):
        T.set_theme(name)
        if hasattr(self, "act_theme"):
            self.act_theme.setChecked(T.palette().dark)
        self._apply_look()

    def _toggle_theme(self):
        self._set_theme("light" if T.palette().dark else "dark")

    def _set_scale(self, value: float):
        T.set_scale(value)
        self._apply_look()
        self.status.refresh_zoom()

    def _zoom(self, direction: int):
        steps = list(T.SCALE_STEPS)
        cur = min(range(len(steps)), key=lambda i: abs(steps[i] - T.scale()))
        self._set_scale(steps[max(0, min(len(steps) - 1, cur + direction))])

    def _set_density(self, key: str):
        T.set_density(key)
        self._apply_look()

    def _set_language(self, code: str):
        """Dili değiştirir ve pencereyi yeni dille yeniden kurar.

        Analiz sonucu, kaynak yolu ve açık sayfa korunur; Qt'de metinleri tek
        tek güncellemek yerine pencereyi yeniden kurmak hem daha güvenilir
        hem de gözle görülür bir gecikme yaratmıyor.
        """
        if code == get_language():
            return
        set_language(code)
        from ..parser import settings as st
        data = st.load()
        data["language"] = code
        st.save(data)
        state = {"result": self.result, "source": self.p_analysis.source.text(),
                 "page": self.current_key(), "project": self.project_path}
        new = MainWindow()
        new.p_analysis.source.setText(state["source"])
        new.project_path = state["project"]
        if state["result"] is not None:
            new.apply_result(state["result"], announce=False)
        new.show()
        if state["page"]:
            new.show_page(state["page"])
        app = QApplication.instance()
        app.setProperty("wi_main", new)
        self.close()
        self.deleteLater()

    # ============================================================== analiz
    def pick_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, t("dlg.pick_file"), self.p_analysis.source.text().strip(),
            f"WebI / BIAR (*.wid *.biar *.lcmbiar);;Web Intelligence (*.wid);;"
            f"BIAR/LCMBIAR (*.biar *.lcmbiar);;{t('dlg.all_files')} (*.*)")
        if path:
            self.p_analysis.source.setText(path)
            self.show_page("analysis")
            self.set_status(t("status.selected"))
            self.status.set_source(path)

    def pick_folder(self):
        path = QFileDialog.getExistingDirectory(
            self, t("dlg.pick_folder"), self.p_analysis.source.text().strip())
        if path:
            self.p_analysis.source.setText(path)
            self.show_page("analysis")
            self.set_status(t("status.selected"))
            self.status.set_source(path)

    def _analyze_folder(self, path: str):
        self.p_analysis.source.setText(path)
        self.show_page("analysis")
        self.analyze()

    def analyze(self):
        if self._thread is not None and self._thread.isRunning():
            return
        path = self.p_analysis.source.text().strip().strip('"')
        if not path:
            dlg.info(self, t("dlg.no_path"))
            return
        if not os.path.exists(path):
            dlg.error(self, f'{t("dlg.path_missing")}\n{path}')
            return
        self.set_status(t("status.analyzing"))
        self.setCursor(Qt.BusyCursor)
        self._worker = _AnalyzeWorker(path)
        self._thread = QThread(self)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progressed.connect(
            lambda d, tot: self.set_status(t("status.analyzing"), d, tot))
        self._worker.done.connect(self._analysis_done)
        self._worker.failed.connect(self._analysis_failed)
        self._thread.start()

    def _stop_thread(self):
        self.unsetCursor()
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(3000)
            self._thread = None
            self._worker = None

    def _analysis_failed(self, message: str):
        self._stop_thread()
        self.set_status(t("status.error"))
        dlg.error(self, f'{t("dlg.analysis_error")}\n{message}')

    def _analysis_done(self, res):
        self._stop_thread()
        self.apply_result(res)

    def apply_result(self, res, announce: bool = True):
        """Sonucu BÜTÜN sayfalara dağıtır — tek giriş noktası."""
        self.result = res
        source = getattr(res, "source", "") or self.p_analysis.source.text()
        for page in (self.p_analysis, self.p_universes, self.p_schema,
                     self.p_foundation, self.p_impact, self.p_notes):
            fn = getattr(page, "set_result", None)
            if callable(fn):
                fn(res)
        self._refresh_home()
        self.status.set_source(source)
        n_obj = len(res.all_objects)
        if announce:
            self.set_status(f"{len(res.reports)} {t('summary.reports')} · "
                            f"{n_obj} {t('summary.objects')}")
            if n_obj:
                self.show_page("analysis")
            elif getattr(res, "universe_defs", None):
                self.show_page("universes")
            else:
                self.show_page("notes")

    def reset(self):
        """Açılış durumuna döner: yol, sonuç ve süzgeçler temizlenir."""
        self.result = None
        self.p_analysis.source.setText("")
        for page in (self.p_analysis, self.p_universes, self.p_schema,
                     self.p_foundation, self.p_impact, self.p_notes):
            fn = getattr(page, "set_result", None)
            if callable(fn):
                fn(None)
        self.project_path = None
        self.setWindowTitle(t("app.title"))
        self.status.set_source("")
        self._refresh_home()
        self.set_status(t("status.ready"))

    def _refresh_home(self):
        self.p_home.set_state(self.result, self.p_analysis.source.text())
        self.p_home.set_recent(self.recent_list(), self.project_load)

    # ============================================================ dışa aktar
    def _export(self, kind: str):
        if kind == "uni_csv":
            self._export_universe_csv()
            return
        if kind in ("xlsx", "csv"):
            objects = self.p_analysis.filtered_objects()
            if not objects:
                dlg.info(self, t("dlg.nothing_export"))
                return
            if kind == "xlsx":
                self._save_and_run(
                    t("dlg.save_excel"), "webi_nesneler.xlsx", "Excel (*.xlsx)",
                    lambda p: _export_xlsx(objects, p, self.result),
                    t("dlg.excel_saved"), t("dlg.excel_error"))
            else:
                self._save_and_run(
                    t("dlg.save_csv"), "webi_nesneler.csv", "CSV (*.csv)",
                    lambda p: _export_csv(objects, p),
                    t("dlg.csv_saved"), t("dlg.csv_error"))
            return
        if self.result is None or not self.result.reports:
            dlg.info(self, t("dlg.nothing_export"))
            return
        if kind == "dict":
            self._export_dictionary()
        elif kind == "migration":
            self._export_migration()

    def _export_universe_csv(self):
        """Universe listesini CSV'ye yazar (ekranda GÖRÜNEN satırlar)."""
        if not self.p_universes.table.visible_rows():
            dlg.info(self, t("dlg.nothing_export"))
            return
        self._save_and_run(
            t("dlg.save_csv"), "universe_listesi.csv", "CSV (*.csv)",
            self.p_universes.table.export_csv,
            t("dlg.csv_saved"), t("dlg.csv_error"))

    def _save_and_run(self, title: str, initial: str, filters: str,
                      work: Callable[[str], None], ok_text: str,
                      fail_text: str):
        path, _ = QFileDialog.getSaveFileName(self, title, initial, filters)
        if not path:
            return
        try:
            work(path)
        except Exception as exc:                        # noqa: BLE001
            dlg.error(self, f"{fail_text}\n{exc}")
            return
        self.set_status(f"{ok_text} {path}")
        self.toast(ok_text)
        dlg.info(self, f"{ok_text}\n{path}")

    def _export_dictionary(self):
        """Devir teslim veri sözlüğü (Word).

        Yüklü bir PowerDesigner modeli varsa iş açıklamaları da girer; yoksa
        belge yalnız zinciri anlatır — model isteyip kullanıcıyı durdurmuyoruz,
        çünkü sözlüğün asıl değeri zincirin kendisinde.
        """
        path, _ = QFileDialog.getSaveFileName(
            self, t("dlg.save_dict"), "veri_sozlugu.docx", "Word (*.docx)")
        if not path:
            return
        from .. import reporting
        from ..parser import lineage as L, lint as _lint
        self.set_status(t("dlg.dict_running"))
        QApplication.processEvents()
        model = self.p_impact.model()
        try:
            ix = L.build_index(self.result)
            reporting.export_data_dictionary(
                ix, path, model=model, result=self.result,
                lint_report=_lint.check(self.result, ix))
        except Exception as exc:                        # noqa: BLE001
            self.set_status(t("status.ready"))
            dlg.error(self, f'{t("dlg.dict_error")}\n{exc}')
            return
        self.set_status(f'{t("dlg.dict_saved")} {path}')
        extra = "" if model is not None else "\n\n" + t("dlg.dict_no_model")
        dlg.info(self, f'{t("dlg.dict_saved")}\n{path}{extra}')

    def _export_migration(self):
        """Power BI / Tableau göç envanteri."""
        path, _ = QFileDialog.getSaveFileName(
            self, t("dlg.save_migration"), "goc_envanteri.xlsx",
            "Excel (*.xlsx)")
        if not path:
            return
        from .. import reporting
        from ..parser import lineage as L, migrate as _migrate
        self.set_status(t("dlg.migration_running"))
        QApplication.processEvents()
        try:
            env = _migrate.build(self.result, L.build_index(self.result))
            reporting.export_migration(env, path)
        except Exception as exc:                        # noqa: BLE001
            self.set_status(t("status.ready"))
            dlg.error(self, f'{t("dlg.migration_error")}\n{exc}')
            return
        self.set_status(f'{t("dlg.migration_saved")} {path}')
        dlg.info(self, "%s\n%s\n\n%s\n\n%s" % (
            t("dlg.migration_saved"), path, env.summary(),
            "\n\n".join("• " + c for c in env.caveats)))

    # ====================================================== universe .wiuni
    def universes_export(self):
        """Universe tanımlarını ve okunmuş şemayı tek dosyaya yazar (.wiuni).

        Amaç: içeriği CMS'e bağlanabilen bir makinede okuyup, bağlanamayan bir
        makinede yalnız GÖRÜNTÜLEMEK. Proje dosyasından farkı: rapor
        çözümlemesi taşınmaz, yalnız universe + şema bilgisi.
        """
        import json
        from ..parser.serialize import result_to_dict
        defs = list(getattr(self.result, "universe_defs", []) or [])
        if not defs:
            dlg.info(self, t("uni.none"))
            return
        path, _ = QFileDialog.getSaveFileName(
            self, t("uni.export_all"), "universe_sema.wiuni",
            f"{t('uni.file_type')} (*.wiuni);;JSON (*.json)")
        if not path:
            return
        full = result_to_dict(self.result)
        data = {"format": UNI_FORMAT, "version": 1,
                "source": getattr(self.result, "source", ""),
                "connections": full.get("connections", []),
                "universe_defs": full.get("universe_defs", [])}
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
        except OSError as exc:
            dlg.error(self, f'{t("dlg.csv_error")}\n{exc}')
            return
        with_schema = sum(1 for u in defs if u.has_schema)
        self.set_status(f'{t("dlg.csv_saved")} {path}')
        dlg.info(self, f'{t("dlg.csv_saved")}\n{path}\n\n'
                       f'{len(defs)} universe  ·  {with_schema} '
                       f'{t("uni.with_schema")}')

    def universes_import(self) -> bool:
        """`.wiuni` dosyasındaki universe/şema bilgisini yükleyip gösterir."""
        import json
        from ..parser.serialize import dict_to_result
        path, _ = QFileDialog.getOpenFileName(
            self, t("uni.import"), "",
            f"{t('uni.file_type')} (*.wiuni);;JSON (*.json);;"
            f"{t('dlg.all_files')} (*.*)")
        if not path:
            return False
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except Exception as exc:                        # noqa: BLE001
            dlg.error(self, f'{t("uni.import_failed")}\n{exc}')
            return False
        if data.get("format") != UNI_FORMAT or "universe_defs" not in data:
            dlg.error(self, t("uni.import_wrong"))
            return False
        temp = dict_to_result({"source": data.get("source", ""), "notes": [],
                               "reports": [],
                               "connections": data.get("connections", []),
                               "universe_defs": data.get("universe_defs", [])})
        if self.result is None:
            self.result = AnalysisResult()
        existing = {(u.cuid or u.name): u for u in self.result.universe_defs}
        added = updated = 0
        for u in temp.universe_defs:
            key = u.cuid or u.name
            if key in existing:
                i = self.result.universe_defs.index(existing[key])
                self.result.universe_defs[i] = u
                updated += 1
            else:
                self.result.universe_defs.append(u)
                added += 1
        if not self.result.connections:
            self.result.connections = list(temp.connections)
        self.apply_result(self.result, announce=False)
        self.show_page("universes")
        self.set_status(f"{t('uni.import_ok')}  +{added}  ~{updated}")
        return True

    def read_universe_content(self):
        """Seçili (ya da tüm) universe'lerin içeriğini CMS oturumuyla okur."""
        defs = list(getattr(self.result, "universe_defs", []) or [])
        if not defs:
            dlg.info(self, t("uni.none"))
            return
        from ..parser import cms_download as cms
        ready, why = cms.universe_environment_status()
        if not ready:
            dlg.error(self, f'{t("uni.env_missing")}\n\n{why}')
            return
        from ..ui import connection as conn
        from .dialogs.unicontent import UniverseContentDialog
        UniverseContentDialog(self, defs, self._universe_content_done,
                              conn.load(),
                              selected=self.p_universes.selected_universe())

    def _universe_content_done(self, read_result):
        """UniverseReader sonucunu UniverseInfo nesnelerine işler."""
        from ..parser.models import resolve_aliases
        by_name: dict[str, object] = {}
        for u in getattr(self.result, "universe_defs", []) or []:
            by_name.setdefault(os.path.splitext(u.name)[0].lower(), u)
        filled = 0
        for st in read_result.universes:
            u = by_name.get(os.path.splitext(st.name)[0].lower())
            if u is None:
                continue
            u.objects = st.objects or []
            u.tables = st.tables or {}
            u.content_error = st.error or ""
            u.content_source = st.source or ""
            u.table_infos = resolve_aliases(st.table_infos or [])
            u.joins = st.joins or []
            u.contexts = st.contexts or []
            u.settings = st.settings or {}
            u.parameters = st.parameters or []
            u.lovs = st.lovs or []
            u.navigation_paths = st.navigation_paths or []
            u.aggregates = st.aggregates or []
            u.views = st.views or []
            u.df_settings = st.df_settings or {}
            if u.has_content:
                filled += 1
        self.apply_result(self.result, announce=False)
        self.set_status(f"{filled} {t('uni.filled')}")
        self.toast(f"{filled} {t('uni.filled')}")

    # =============================================================== proje
    def _project_data(self) -> dict:
        """Projede saklanan bilgiler (kimlik bilgisi ASLA yazılmaz)."""
        from ..parser.serialize import result_to_dict
        return {
            "version": 2,
            "source_path": self.p_analysis.source.text().strip(),
            "analysis": result_to_dict(self.result) if self.result else None,
            "cms": {
                "host": self.p_cms.host.text().strip(),
                "user": self.p_cms.user.text().strip(),
                "auth": self.p_cms.auth.currentText(),
                "outdir": self.p_cms.outdir.text().strip(),
                "top": self.p_cms.top_limit.currentText(),
                "dependencies": self.p_cms.deps.isChecked(),
            },
            "view": {"page": self.current_key(),
                     "subpage": self.p_analysis.current_subpage()},
        }

    def project_new(self):
        if self.result is not None and not dlg.ask(
                self, t("dlg.new_project_confirm")):
            return
        self.reset()
        self.show_page("home")

    def project_save(self):
        if self.project_path:
            self._project_write(self.project_path)
        else:
            self.project_save_as()

    def project_save_as(self):
        path, _ = QFileDialog.getSaveFileName(
            self, t("dlg.save_project"), self._default_project_name(),
            f"{t('dlg.project_type')} (*.wiproj);;{t('dlg.all_files')} (*.*)")
        if path:
            self._project_write(path)

    def _default_project_name(self) -> str:
        source = self.p_analysis.source.text().strip()
        if source:
            name = os.path.splitext(os.path.basename(source.rstrip("\\/")))[0]
            if name:
                return name + ".wiproj"
        return "analiz.wiproj"

    def _project_write(self, path: str):
        import json
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self._project_data(), f, ensure_ascii=False, indent=1)
        except OSError as exc:
            dlg.error(self, f"{t('dlg.project_save_failed')}\n{exc}")
            return
        self.project_path = path
        self.recent_add(path)
        self.setWindowTitle(f"{t('app.title')} — {os.path.basename(path)}")
        n = len(self.result.all_objects) if self.result else 0
        self.set_status(f'{t("dlg.project_saved")} {path}'
                        + (f'  ({n} {t("summary.objects")})' if n else ""))
        self.toast(t("dlg.project_saved"))

    def project_open(self):
        path, _ = QFileDialog.getOpenFileName(
            self, t("dlg.open_project"), "",
            f"{t('dlg.project_type')} (*.wiproj);;{t('dlg.all_files')} (*.*)")
        if path:
            self.project_load(path)

    def project_load(self, path: str):
        import json
        if not os.path.exists(path):
            dlg.error(self, f'{t("dlg.project_open_failed")}\n{path}')
            self._refresh_recent_menu()
            self._refresh_home()
            return
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except Exception as exc:                        # noqa: BLE001
            dlg.error(self, f'{t("dlg.project_open_failed")}\n{exc}')
            return
        self.project_path = path
        self.recent_add(path)
        self.setWindowTitle(f"{t('app.title')} — {os.path.basename(path)}")
        self.p_analysis.source.setText(data.get("source_path", ""))
        c = data.get("cms", {}) or {}
        self.p_cms.apply_connection({"host": c.get("host", ""),
                                     "user": c.get("user", ""),
                                     "auth": c.get("auth", "secEnterprise")})
        if c.get("outdir"):
            self.p_cms.outdir.setText(c["outdir"])
        if c.get("top"):
            self.p_cms.top_limit.setCurrentText(str(c["top"]))
        self.p_cms.deps.setChecked(bool(c.get("dependencies", False)))

        analysis = data.get("analysis")
        if analysis:
            from ..parser.serialize import dict_to_result
            try:
                self.apply_result(dict_to_result(analysis), announce=False)
                self.set_status(
                    f'{t("dlg.project_opened")} {os.path.basename(path)} — '
                    f'{len(self.result.reports)} {t("summary.reports")}, '
                    f'{len(self.result.all_objects)} {t("summary.objects")}')
            except Exception as exc:                    # noqa: BLE001
                dlg.error(self, f'{t("dlg.analysis_load_failed")}\n{exc}')
                analysis = None
        view = data.get("view", {}) or {}
        if view.get("subpage"):
            self.p_analysis.show_subpage(view["subpage"])
        self.show_page(view.get("page") or
                       ("analysis" if analysis else "home"))
        if not analysis:
            self.set_status(f'{t("dlg.project_opened")} {path}')
            src = self.p_analysis.source.text().strip()
            if src and os.path.exists(src) and dlg.ask(
                    self, t("dlg.project_no_analysis")):
                self.analyze()

    # ----------------------------------------------------- son açılanlar
    def recent_list(self) -> list[str]:
        from ..parser import settings as st
        raw = st.load().get(RECENT_KEY) or []
        return [p for p in raw if isinstance(p, str) and os.path.exists(p)]

    def recent_add(self, path: str):
        from ..parser import settings as st
        fresh = [path] + [p for p in self.recent_list()
                          if os.path.normcase(p) != os.path.normcase(path)]
        data = st.load()
        data[RECENT_KEY] = fresh[:RECENT_MAX]
        st.save(data)
        st.reload()
        self._refresh_recent_menu()
        self._refresh_home()

    def recent_clear(self):
        from ..parser import settings as st
        data = st.load()
        data[RECENT_KEY] = []
        st.save(data)
        st.reload()
        self._refresh_recent_menu()
        self._refresh_home()

    def _refresh_recent_menu(self):
        menu = getattr(self, "m_recent", None)
        if menu is None:
            return
        menu.clear()
        items = self.recent_list()
        if not items:
            a = menu.addAction(t("menu.file.recent_empty"))
            a.setEnabled(False)
            return
        for p in items:
            a = menu.addAction(os.path.basename(p))
            a.setToolTip(p)
            a.triggered.connect(lambda _c=False, q=p: self.project_load(q))
        menu.addSeparator()
        self._act(menu, t("menu.file.recent_clear"), self.recent_clear)

    # ================================================================ depo
    def store_save(self):
        """Analizi ortak anlık görüntü deposuna (SQLite) yazar.

        Depo paylaşmanın karşılığı: sonuç ortak bir dosyaya tarihli olarak
        yazılır; ekipteki herkes okuyabilir, karşılaştırabilir ve SQL ile
        sorgulayabilir.
        """
        if self.result is None:
            dlg.info(self, t("dlg.project_no_analysis"))
            return
        path, _ = QFileDialog.getSaveFileName(
            self, t("menu.file.store"), "lineage.db",
            f"Lineage (*.db);;{t('dlg.all_files')} (*.*)",
            options=QFileDialog.DontConfirmOverwrite)
        if not path:
            return
        label, ok = QInputDialog.getText(self, t("menu.file.store"),
                                         t("store.label_prompt"))
        if not ok:
            return
        from ..parser import lint as _lint
        from ..store import open_store, save_snapshot
        self.set_status(t("store.saving"))
        QApplication.processEvents()
        try:
            ix = self.p_impact.index()
            conn = open_store(path)
            try:
                sid = save_snapshot(conn, self.result, ix,
                                    _lint.check(self.result, ix) if ix else None,
                                    label=label or "")
            finally:
                conn.close()
        except Exception as exc:                        # noqa: BLE001
            self.set_status(t("status.ready"))
            dlg.error(self, f'{t("store.failed")}\n{exc}')
            return
        self.set_status(t("status.ready"))
        dlg.info(self, t("store.saved") % (sid, path))

    # ============================================================== araçlar
    def edit_lcmbiar(self):
        from .dialogs.lcmbiar import open_editor
        open_editor(self, self)

    def rename_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, t("dlg.rename_pick"), "",
            f"WebI / BIAR (*.wid *.biar *.lcmbiar);;"
            f"{t('dlg.all_files')} (*.*)")
        if not path:
            return
        current = os.path.basename(path)
        new, ok = QInputDialog.getText(self, t("app.title"),
                                       t("dlg.rename_prompt"), text=current)
        if not ok or not new or new == current:
            return
        target = os.path.join(os.path.dirname(path), new)
        if os.path.exists(target):
            dlg.error(self, t("dlg.rename_exists"))
            return
        try:
            os.rename(path, target)
        except OSError as exc:
            dlg.error(self, f'{t("dlg.rename_failed")}\n{exc}')
            return
        self.set_status(f'{t("dlg.renamed")} {current} → {new}')
        dlg.info(self, f'{t("dlg.renamed")}\n{new}')

    def open_settings(self):
        from .dialogs.settings import open_settings
        if open_settings(self, on_saved=self._settings_saved):
            self._settings_saved()

    def _settings_saved(self):
        """Yollar değişince CMS sayfasındaki ortam durumunu tazeler."""
        from ..parser import cms_download as cms, settings as st
        st.reload()
        ok, msg = cms.lcm_environment_status()
        self.p_cms.env_ok = ok
        self.p_cms.env.set_text(msg.replace("\n", "   ·   "))
        self.p_cms.env.set_tone("ok" if ok else "warn")

    def open_unimap(self):
        from ..parser import unimap
        from .dialogs.unimap import open_unimap
        try:
            open_unimap(self)
        except ImportError:
            p = unimap.map_path()
            os.makedirs(os.path.dirname(p), exist_ok=True)
            if not os.path.exists(p):
                with open(p, "w", encoding="utf-8") as f:
                    f.write("{\n}\n")
            dlg.info(self, f'{t("menu.settings.unimap")}\n{p}')

    def show_env_info(self):
        from ..parser import cms_download as cms
        lcm_ok, lcm_msg = cms.lcm_environment_status()
        sdk_ok, sdk_msg = cms.environment_status()
        dlg.info(self, f"LCM CLI: {'✓' if lcm_ok else '✗'}\n{lcm_msg}\n\n"
                       f"BOE SDK: {'✓' if sdk_ok else '✗'}\n{sdk_msg}",
                 t("menu.settings.env"))

    def show_about(self):
        """Uygulamanın adı, sürümü, geliştireni ve iletişim bilgisi."""
        from .. import kimlik
        dlg.info(self, "\n".join(kimlik.hakkinda_satirlari()),
                 t("menu.help.about"))

    # =============================================================== kapanış
    def closeEvent(self, event):
        """Çalışan bir iş varken kazara kapanmayı önler."""
        busy = []
        if self._thread is not None and self._thread.isRunning():
            busy.append(t("status.analyzing"))
        if getattr(self.p_cms, "running", False):
            busy.append(t("cms.joblog"))
        if self.p_purge.busy():
            busy.append(t("purge.title"))
        if busy and not dlg.ask(self, t("dlg.busy_confirm") + "\n\n"
                                + "\n".join(busy), danger=True):
            event.ignore()
            return
        self._stop_thread()
        self.p_purge.shutdown()
        event.accept()


# ----------------------------------------------------------------- yardımcı
def _export_xlsx(objects, path, result):
    from ..export import export_xlsx
    export_xlsx(objects, path, result)


def _export_csv(objects, path):
    from ..export import export_csv
    export_csv(objects, path)


# ------------------------------------------------------------------- giriş
def main(argv: list[str] | None = None) -> int:
    """Qt arayüzünü başlatır."""
    argv = list(sys.argv if argv is None else argv)
    from ..parser import settings as st

    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("WebI Inspector")
    app.setOrganizationName("WebI Inspector")

    lang = st.get("language")
    if lang in [c for c, _n in LANGUAGES]:
        set_language(lang)

    scale = st.get("ui_scale")
    try:
        scale_value = float(scale) if scale else None
    except ValueError:
        scale_value = None
    style.apply(app, theme=st.get("ui_theme") or "light", scale=scale_value,
                density=st.get("ui_density") or "cozy")

    def _excepthook(kind, value, tb):
        """Beklenmeyen hatada pencereyi kapatma — kullanıcıya göster."""
        text = "".join(traceback.format_exception(kind, value, tb))
        sys.stderr.write(text)
        QMessageBox.critical(None, t("app.title"),
                             f'{t("dlg.analysis_error")}\n\n{value}')

    sys.excepthook = _excepthook

    win = MainWindow()
    app.setProperty("wi_main", win)
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
