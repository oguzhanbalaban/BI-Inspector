"""Universe eşleme düzenleyicisi — CUID → universe adı.

NEDEN VAR:
    Bazı raporların universe adı ne belgenin içinde ne de arşivde okunabilir
    yerde bulunur (yalnız şifreli DP_DSL'de). `parser/unimap` iki yol sunar:
    analizde çözülen eşleşmeleri ÖĞRENİR, çözülemeyenleri de kullanıcı CMC'den
    bulup ELLE ekler. Bu pencere o elle besleme işinin yüzü.

TK SÜRÜMÜNDEN FARKI:
    Tk sürümü bir düzenleyici değildi: dosyayı yoksa oluşturup `os.startfile`
    ile Not Defteri'ne açıyor, açılamazsa yolu bir ileti kutusunda
    gösteriyordu. Ham JSON'u Not Defteri'nde düzenlemek — tek bir eksik
    virgül bütün eşlemeyi sessizce çöpe atar, çünkü `load_map()` hatayı
    yutup boş sözlük döndürür.

    Burada eşleşmeler tabloda düzenlenir, dosya biçimi uygulamanın kendi
    yazdığı biçimle BİREBİR aynıdır (sıralı anahtar, indent=1, ensure_ascii
    kapalı). Not Defteri yolu da korundu: "Dosyada Aç" düğmesi tam olarak
    Tk'nin yaptığı işi yapar, aynı geri düşüşüyle birlikte.

DOSYAYI DOĞRUDAN OKURUZ, `load_map()` ile değil: `WEBI_INSPECTOR_NO_UNIMAP=1`
ayarlıyken `load_map()` bilerek boş döner (testler deterministik kalsın diye)
ve düzenleyici dolu bir dosyayı boş göstermiş olurdu. Env değişkeni varsa
bunun yerine bir uyarı şeridi çıkar.
"""

from __future__ import annotations

import json
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFileDialog, QLineEdit

from ...parser import unimap as um
from ...ui import i18n
from ...ui.i18n import t
from .. import tokens as T
from .. import widgets as W
from ..table import Column, DataTable
from .base import Sheet, info as show_info, path_field

i18n.register({
    "dlg2.map.title": {"tr": "Universe Eşleme Dosyası",
                       "en": "Universe Mapping File"},
    "dlg2.map.subtitle": {
        "tr": "CUID → universe adı. Arşivde çözülemeyen universe'ler için "
              "CMC'de CUID'i bulup adı buraya bir kez yazın; sonraki tüm "
              "analizlerde kalıcı olarak çözülür.",
        "en": "CUID → universe name. For universes the archive cannot resolve, "
              "find the CUID in the CMC and enter the name once; every later "
              "analysis resolves it permanently."},
    "dlg2.map.col_cuid": {"tr": "CUID", "en": "CUID"},
    "dlg2.map.col_name": {"tr": "Universe adı", "en": "Universe name"},
    "dlg2.map.add": {"tr": "Ekle / Güncelle", "en": "Add / Update"},
    "dlg2.map.editor": {"tr": "Eşleşme ekle ya da düzenle",
                        "en": "Add or edit a mapping"},
    "dlg2.map.editor_hint": {
        "tr": "Tablodan bir satır seçmek kutuları doldurur; adı değiştirip "
              "'Ekle / Güncelle' demek o eşleşmeyi günceller.",
        "en": "Picking a row fills the boxes; change the name and press "
              "'Add / Update' to update that mapping."},
    "dlg2.map.delete": {"tr": "Seçileni Sil", "en": "Delete Selected"},
    "dlg2.map.open_file": {"tr": "Dosyada Aç", "en": "Open File"},
    "dlg2.map.open_failed": {
        "tr": "Dosya dış düzenleyicide açılamadı. Yolu:",
        "en": "The file could not be opened in an external editor. Path:"},
    "dlg2.map.need_both": {"tr": "CUID ve universe adı zorunludur.",
                           "en": "CUID and universe name are both required."},
    "dlg2.map.updated": {"tr": "Bu CUID zaten vardı — adı güncellendi.",
                         "en": "This CUID already existed — its name was updated."},
    "dlg2.map.added": {"tr": "Eşleşme eklendi.", "en": "Mapping added."},
    "dlg2.map.removed": {"tr": "{0} eşleşme silindi.", "en": "{0} mappings deleted."},
    "dlg2.map.dirty": {"tr": "kaydedilmedi", "en": "unsaved"},
    "dlg2.map.unsaved_confirm": {
        "tr": "Kaydedilmemiş değişiklikler var. Yine de kapatılsın mı?",
        "en": "There are unsaved changes. Close anyway?"},
    "dlg2.map.saved": {"tr": "Eşleme kaydedildi:", "en": "Mapping saved:"},
    "dlg2.map.save_failed": {"tr": "Eşleme kaydedilemedi:",
                             "en": "The mapping could not be saved:"},
    "dlg2.map.read_failed": {"tr": "Eşleme dosyası okunamadı:",
                             "en": "The mapping file could not be read:"},
    "dlg2.map.disabled": {
        "tr": "WEBI_INSPECTOR_NO_UNIMAP=1 ayarlı: analiz sırasında eşleme "
              "dosyası KULLANILMIYOR. Buradaki düzenleme dosyaya yazılır ama "
              "değişken kaldırılana kadar etkisi olmaz.",
        "en": "WEBI_INSPECTOR_NO_UNIMAP=1 is set: the mapping file is NOT used "
              "during analysis. Edits here are written to the file but have no "
              "effect until the variable is removed."},
    "dlg2.map.empty": {"tr": "Henüz eşleşme yok", "en": "No mappings yet"},
    "dlg2.map.count": {"tr": "eşleşme", "en": "mappings"},
    "dlg2.map.export": {"tr": "Listeyi CSV'ye aktar",
                        "en": "Export the list to CSV"},
})


class _Pair:
    """Tablo satırı — CUID ve ad."""

    __slots__ = ("cuid", "name")

    def __init__(self, cuid: str, name: str):
        self.cuid, self.name = cuid, name


class UnimapEditor(Sheet):
    """Universe eşleme dosyasının düzenleyicisi."""

    def __init__(self, parent=None):
        super().__init__(parent, title=t("dlg2.map.title"),
                         subtitle=t("dlg2.map.subtitle"), icon_name="layers",
                         size=(900, 660))
        self.path = um.map_path()
        self._dirty = False
        self._saved_once = False
        self._data: dict[str, str] = {}

        # Tk sürümü dosyayı yoksa oluşturuyordu; aynısı korunuyor ki
        # "Dosyada Aç" her zaman açılacak bir şey bulsun.
        self._ensure_file()

        if os.environ.get("WEBI_INSPECTOR_NO_UNIMAP") == "1":
            self.add(W.Banner(t("dlg2.map.disabled"), "warn"))

        # --- dosya yolu ----------------------------------------------------
        where = W.hbox(gap=T.SP.sm)
        where.addWidget(W.label(t("set.saved_to"), "faint"))
        where.addWidget(path_field(self.path, self), 1)
        self.dirty_badge = W.Badge(t("dlg2.map.dirty"), "warn")
        self.dirty_badge.setVisible(False)
        where.addWidget(self.dirty_badge)
        self.add_layout(where)

        # --- süzme ---------------------------------------------------------
        tools = W.hbox(gap=T.SP.sm)
        self.search = QLineEdit(self)
        self.search.setPlaceholderText(t("common.search"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._on_search)
        tools.addWidget(self.search, 1)
        self.count_label = W.label("", "faint")
        tools.addWidget(self.count_label)
        # Tabloya dokunan eylemler tablonun ÜSTÜNDE durur; aşağıdaki kart
        # yalnız tek bir eşleşmeyi yazmak için.
        tools.addWidget(W.button(t("dlg2.map.delete"), "danger", "trash",
                                 self._delete_selected))
        tools.addWidget(W.icon_button("export", t("dlg2.map.export"),
                                      self._export_csv))
        tools.addWidget(W.icon_button("refresh", t("common.refresh"),
                                      self._reload_asked))
        self.add_layout(tools)

        # --- tablo ----------------------------------------------------------
        self.table = DataTable([
            Column("cuid", t("dlg2.map.col_cuid"), 300, mono=True),
            Column("name", t("dlg2.map.col_name"), 320, stretch=True),
        ], parent=self)
        self.table.setMinimumHeight(T.px(170))
        self.table.sortByColumn(0, Qt.AscendingOrder)
        self.table.selection_changed.connect(self._on_pick)
        self.table.row_activated.connect(self._on_pick)
        self.body.addWidget(self.table, 1)

        # --- ekleme/düzenleme satırı ---------------------------------------
        editor = W.Card(t("dlg2.map.editor"), t("dlg2.map.editor_hint"))
        form = W.FormGrid(170, editor)
        self.e_cuid = QLineEdit(editor)
        self.e_cuid.setObjectName("Mono")       # CUID makine jetonu
        self.e_cuid.setPlaceholderText("Ad2x9kQ…")
        form.add(t("dlg2.map.col_cuid"), self.e_cuid)
        self.e_name = QLineEdit(editor)
        self.e_name.returnPressed.connect(self._apply_row)
        form.add(t("dlg2.map.col_name"), self.e_name)
        editor.add(form)
        row = W.hbox(gap=T.SP.sm)
        row.addStretch(1)
        row.addWidget(W.button(t("dlg2.map.add"), "", "plus", self._apply_row))
        editor.add_layout(row)
        self.add(editor)

        # --- komutlar --------------------------------------------------------
        self.add_command(W.button(t("dlg2.map.open_file"), "", "external",
                                  self._open_external))
        self.command_stretch()
        self.add_command(W.button(t("common.close"), "", "", self.close))
        self.btn_save = self.add_command(
            W.button(t("common.save"), "primary", "save", self._save))
        self.btn_save.setDefault(True)

        self._reload()

    # ------------------------------------------------------------------ dosya
    def _ensure_file(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            if not os.path.exists(self.path):
                with open(self.path, "w", encoding="utf-8") as f:
                    f.write("{\n}\n")
        except OSError:
            pass            # yazılamıyorsa düzenleyici yine de açılsın

    def _read_file(self) -> dict[str, str]:
        """Dosyayı DOĞRUDAN okur (bkz. modül başlığı)."""
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            return {str(k): str(v) for k, v in data.items()}
        except FileNotFoundError:
            return {}
        except Exception as exc:                    # noqa: BLE001
            self.error(t("dlg2.map.read_failed") + "\n" + str(exc))
            return {}

    def _reload_asked(self):
        if self._dirty and not self.ask(t("dlg2.map.unsaved_confirm")):
            return
        self._reload()

    def _reload(self):
        self._data = self._read_file()
        self._set_dirty(False)
        self._refresh_table()

    def _refresh_table(self):
        rows = [_Pair(k, v) for k, v in sorted(self._data.items(),
                                               key=lambda kv: kv[0].lower())]
        self.table.set_rows(rows)
        self._refresh_count()

    def _refresh_count(self):
        n = self.table.visible_count()
        total = len(self._data)
        text = f"{total} {t('dlg2.map.count')}" if total else t("dlg2.map.empty")
        if n != total:
            text = f"{n} / {total} {t('dlg2.map.count')}"
        self.count_label.setText(text)
        self.set_metric(str(total))

    def _set_dirty(self, on: bool):
        self._dirty = on
        self.dirty_badge.setVisible(on)

    @property
    def dirty(self) -> bool:
        """Kaydedilmemiş değişiklik var mı."""
        return self._dirty

    @property
    def saved(self) -> bool:
        """Bu oturumda dosya en az bir kez kaydedildi mi."""
        return self._saved_once

    # ------------------------------------------------------------------ düzen
    def _on_search(self, term: str):
        self.table.set_term(term)
        self._refresh_count()

    def _on_pick(self, row):
        """Seçilen satır düzenleme kutularına düşer — güncelleme için."""
        if row is None:
            return
        self.e_cuid.setText(row.cuid)
        self.e_name.setText(row.name)

    def _apply_row(self):
        cuid = self.e_cuid.text().strip()
        name = self.e_name.text().strip()
        if not cuid or not name:
            self.info(t("dlg2.map.need_both"))
            return
        existed = cuid in self._data
        self._data[cuid] = name
        self._set_dirty(True)
        self._refresh_table()
        self.toast(t("dlg2.map.updated") if existed else t("dlg2.map.added"))
        self.e_cuid.clear()
        self.e_name.clear()
        self.e_cuid.setFocus()

    def _delete_selected(self):
        rows = [r for r in self.table.selected_rows() if r is not None]
        if not rows:
            self.info(t("ed.select_first"))
            return
        if not self.ask(f"{len(rows)} · " + t("dlg2.map.delete"), danger=True):
            return
        for r in rows:
            self._data.pop(r.cuid, None)
        self._set_dirty(True)
        self._refresh_table()
        self.toast(t("dlg2.map.removed", len(rows)), "warn")

    def _export_csv(self):
        if not self._data:
            self.info(t("dlg2.map.empty"))
            return
        p, _ = QFileDialog.getSaveFileName(self, t("dlg2.map.export"),
                                           "universe_map.csv", "CSV (*.csv)")
        if p:
            n = self.table.export_csv(p)
            self.toast(f"{n} {t('dlg2.map.count')}")

    # ------------------------------------------------------------------ kayıt
    def _save(self) -> bool:
        """Dosyayı uygulamanın kendi yazdığı biçimle BİREBİR aynı yazar."""
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False, indent=1,
                          sort_keys=True)
        except Exception as exc:                    # noqa: BLE001
            self.error(t("dlg2.map.save_failed") + "\n" + str(exc))
            return False
        self._set_dirty(False)
        self._saved_once = True
        show_info(self, t("dlg2.map.saved") + "\n" + self.path,
                  t("dlg2.map.title"))
        return True

    def _open_external(self):
        """Tk sürümünün tam davranışı: dosyayı sistem düzenleyicisinde açar."""
        self._ensure_file()
        try:
            os.startfile(self.path)                 # noqa: S606 - kullanıcı istedi
        except Exception:                           # noqa: BLE001
            show_info(self, t("dlg2.map.open_failed") + "\n" + self.path,
                      t("dlg2.map.title"))

    # ------------------------------------------------------------------ kapat
    def done(self, result: int):
        if (result == QDialog.Accepted or not self._dirty
                or self.ask(t("dlg2.map.unsaved_confirm"))):
            super().done(result)

    # ------------------------------------------------------------------- açma
    @staticmethod
    def open(parent) -> bool:                   # noqa: A003 - QDialog.open
        """Kipli açar; dosya bir kez bile kaydedildiyse True döndürür.

        Çağıran bu bilgiyle eşlemeye bağlı görünümleri tazeler.
        """
        dlg = UnimapEditor(parent)
        dlg.exec()
        return dlg.saved


def open_unimap(parent) -> bool:
    """Tk `app._open_unimap` yerine geçen giriş noktası."""
    return UnimapEditor.open(parent)
