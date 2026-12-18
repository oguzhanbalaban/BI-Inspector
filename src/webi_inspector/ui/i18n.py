"""Dil desteği (Türkçe / İngilizce).

Kullanım:
    from .i18n import t, set_language, get_language
    ttk.Label(parent, text=t("menu.file"))

Dil tercihi kalıcı ayarlarda (settings.json) saklanır. Dil değiştiğinde
arayüz yeniden kurulur; böylece tüm metinler tek seferde güncellenir.

Eksik bir anahtar istenirse anahtarın kendisi döner (sessizce bozulmaz,
eksiklik ekranda görünür).
"""

from __future__ import annotations

LANGUAGES = [("tr", "Türkçe"), ("en", "English")]

_current = "tr"

TRANSLATIONS: dict[str, dict[str, str]] = {
    # ------------------------------------------------- kenar çubuğu / sihirbaz
    "nav.start": {"tr": "Başlangıç", "en": "Start"},
    "nav.analysis": {"tr": "Analiz", "en": "Analysis"},
    "nav.source": {"tr": "Kaynak", "en": "Source"},
    "nav.record": {"tr": "Kayıt", "en": "Record"},
    "nav.brand_sub": {"tr": "Nesne envanteri", "en": "Object inventory"},
    "common.back": {"tr": "← Geri", "en": "← Back"},
    "common.details": {"tr": "Ayrıntı", "en": "Details"},
    "cms.step": {"tr": "Adım", "en": "Step"},
    "cms.step1": {"tr": "Bağlan", "en": "Connect"},
    "cms.step2": {"tr": "Klasör seç", "en": "Select folders"},
    "cms.step3": {"tr": "İndir / Taşı", "en": "Download / Move"},
    "cms.next_folders": {"tr": "Devam → Klasör seç", "en": "Next → Select folders"},
    "cms.next_download": {"tr": "Devam → İndir / Taşı",
                          "en": "Next → Download / Move"},
    "cms.save_conn": {"tr": "Bağlantı Bilgilerini Kaydet",
                      "en": "Save Connection Details"},
    "cms.save_conn_hint": {
        "tr": "Sunucu, kullanıcı ve kimlik doğrulama türü kalıcı ayarlara yazılır. "
              "Parola hiçbir yere kaydedilmez.",
        "en": "Server, user and authentication type are written to the persistent "
              "settings. The password is never stored."},
    "cms.save_conn_ok": {"tr": "KAYDEDİLDİ", "en": "SAVED"},
    "cms.save_conn_nopass": {"tr": "(parola kaydedilmez)",
                             "en": "(password is not stored)"},
    "cms.save_conn_fail": {"tr": "KAYDEDİLEMEDİ:", "en": "COULD NOT SAVE:"},
    "cms.saved_status": {"tr": "Bağlantı bilgileri kaydedildi:",
                         "en": "Connection details saved:"},
    "cms.joblog": {"tr": "İş kaydı", "en": "Job log"},

    # ------------------------------------------------------------------ genel
    "app.title": {"tr": "BI-Inspector", "en": "BI-Inspector"},
    "app.subtitle": {
        "tr": "SAP BusinessObjects Web Intelligence raporlarındaki universe, "
              "dimension ve measure envanteri.",
        "en": "Universe, dimension and measure inventory of SAP BusinessObjects "
              "Web Intelligence reports."},
    # Ana sayfanın başlığı ürün adını TEKRARLAMAZ — kenar çubuğunda zaten
    # yazıyor (ekran görüntüsünde iki kez görünüyordu). Onun yerine sayfanın
    # asıl işini söylüyor: buradan bir iş seçiliyor.
    "home.heading": {"tr": "Ne yapmak istersiniz?",
                     "en": "What would you like to do?"},
    "common.browse": {"tr": "Gözat", "en": "Browse"},
    "common.save": {"tr": "Kaydet", "en": "Save"},
    "common.cancel": {"tr": "İptal", "en": "Cancel"},
    "common.close": {"tr": "Kapat", "en": "Close"},
    "common.clear": {"tr": "Temizle", "en": "Clear"},
    "common.yes": {"tr": "Evet", "en": "Yes"},
    "common.no": {"tr": "Hayır", "en": "No"},
    "common.error": {"tr": "Hata", "en": "Error"},
    "common.warning": {"tr": "Uyarı", "en": "Warning"},

    # ------------------------------------------------------------------- menü
    "menu.file": {"tr": "Dosya", "en": "File"},
    "menu.edit": {"tr": "Düzen", "en": "Edit"},
    "menu.view": {"tr": "Görünüm", "en": "View"},
    "menu.settings": {"tr": "Ayarlar", "en": "Settings"},

    "menu.file.new": {"tr": "Yeni Proje…", "en": "New Project…"},
    "menu.file.import_file": {"tr": "Dosya İçe Aktar…", "en": "Import File…"},
    "menu.file.import_folder": {"tr": "Klasör İçe Aktar…", "en": "Import Folder…"},
    "menu.file.export_xlsx": {"tr": "Dışa Aktar → Excel…", "en": "Export → Excel…"},
    "menu.file.export_csv": {"tr": "Dışa Aktar → CSV…", "en": "Export → CSV…"},
    "menu.file.cms": {"tr": "CMS'ten İndir", "en": "Download from CMS"},
    "menu.file.save": {"tr": "Projeyi Kaydet", "en": "Save Project"},
    "menu.file.save_as": {"tr": "Projeyi Farklı Kaydet…", "en": "Save Project As…"},
    "menu.file.open": {"tr": "Projeyi Aç…", "en": "Open Project…"},
    "menu.file.recent": {"tr": "Son Açılan Projeler", "en": "Recent Projects"},
    "menu.file.recent_empty": {"tr": "(henüz yok)", "en": "(none yet)"},
    "menu.file.recent_clear": {"tr": "Listeyi temizle", "en": "Clear list"},
    "toolbar.save": {"tr": "💾 Kaydet", "en": "💾 Save"},
    "toolbar.save_hint": {
        "tr": "Analiz sonucunun tamamını bir .wiproj dosyasına kaydeder; "
              "sonra kaynak dosyaya gerek kalmadan açılır.",
        "en": "Saves the whole analysis to a .wiproj file; reopens without "
              "needing the source file."},
    "menu.file.share": {"tr": "Paylaş", "en": "Share"},
    "menu.file.exit": {"tr": "Çıkış", "en": "Exit"},

    "menu.edit.lcmbiar": {"tr": "LCMBIAR İçeriğini Düzenle…",
                          "en": "Edit LCMBIAR Contents…"},
    "menu.edit.rename": {"tr": "Dosyayı Yeniden Adlandır…", "en": "Rename File…"},

    "menu.view.home": {"tr": "Ana Sayfa", "en": "Home"},
    "menu.view.analysis": {"tr": "Analiz Sayfası", "en": "Analysis Page"},
    "menu.view.subpages": {"tr": "   ↳ Analiz alt sayfaları",
                           "en": "   ↳ Analysis sub-pages"},
    "menu.view.objects": {"tr": "Tüm Nesneler", "en": "All Objects"},
    "menu.view.tree": {"tr": "Rapor Ağacı", "en": "Report Tree"},
    "menu.view.universe": {"tr": "Universe Kullanımı", "en": "Universe Usage"},
    "menu.view.cms": {"tr": "CMS Bağlantıları", "en": "CMS Connections"},
    "menu.view.notes": {"tr": "Notlar", "en": "Notes"},
    "menu.view.filters": {"tr": "Filtreler", "en": "Filters"},
    "menu.view.cms_only": {"tr": "Yalnız CMS İndirme", "en": "CMS Download Only"},

    "menu.settings.paths": {"tr": "Dosya Yolları / Ortam Ayarları…",
                            "en": "File Paths / Environment Settings…"},
    "menu.settings.language": {"tr": "Dil / Language", "en": "Language / Dil"},
    "menu.settings.unimap": {"tr": "Universe Eşleme Dosyası…",
                             "en": "Universe Mapping File…"},
    "menu.settings.env": {"tr": "Ortam Bilgisi…", "en": "Environment Info…"},
    "menu.help": {"tr": "Yardım", "en": "Help"},
    "menu.help.about": {"tr": "Hakkında", "en": "About"},

    # ------------------------------------------------------------- ana sayfa
    "home.import.title": {"tr": "Dosya / Klasör Aç", "en": "Open File / Folder"},
    "home.import.desc": {
        "tr": "Bir .wid, .biar veya .lcmbiar dosyası ya da\nbunları içeren bir "
              "klasör seçip çözümleyin.",
        "en": "Select and analyze a .wid, .biar or .lcmbiar\nfile, or a folder "
              "containing them."},
    # Sayfa dort yontem sunuyor; biri hicbir sey indirmeden dogrudan hedef
    # CMS'e tasiyor. Eski "CMS'ten Indir" basligi o yontemi gizliyordu.
    "home.cms.title": {"tr": "CMS'ten Taşı ya da İndir",
                       "en": "Move or Download from CMS"},
    "home.cms.desc": {
        "tr": "Raporları LCMBIAR olarak indirin ya da\nhiç dosya üretmeden "
              "hedef CMS'e taşıyın.",
        "en": "Download reports as LCMBIAR, or move them\nstraight to a "
              "target CMS with no files at all."},
    "home.analysis.title": {"tr": "Analiz Sayfası", "en": "Analysis Page"},
    "home.analysis.desc": {
        "tr": "Tüm Nesneler, Rapor Ağacı ve Universe Listesi\nsayfaları arasında "
              "gezinin.",
        "en": "Navigate between All Objects, Report Tree\nand Universe List pages."},
    "home.notes.title": {"tr": "Notlar", "en": "Notes"},
    "home.notes.desc": {"tr": "Çözümleme uyarıları ve açıklamaları görün.",
                        "en": "View analysis warnings and explanations."},
    "home.newproj.title": {"tr": "Yeni Proje", "en": "New Project"},
    "home.newproj.desc": {
        "tr": "Çalışmanızı kaydedebileceğiniz yeni bir proje açın.",
        "en": "Start a new project to save your work."},
    "home.openproj.title": {"tr": "Projeyi Aç", "en": "Open Project"},
    "home.openproj.desc": {
        "tr": "Daha önce kaydettiğiniz bir projeyi (.wiproj) açın.",
        "en": "Open a previously saved project (.wiproj)."},

    # -------------------------------------------------------------- sayfalar
    "page.home": {"tr": "Ana Sayfa", "en": "Home"},
    "page.analysis": {"tr": "Analiz", "en": "Analysis"},
    "page.cms": {"tr": "CMS'ten İndir", "en": "Download from CMS"},
    "page.conn": {"tr": "CMS Bağlantısı", "en": "CMS Connection"},
    # --------------------------------------------------- geri yükleme sayfası
    "page.restore": {"tr": "CMS'e Geri Yükle", "en": "Restore to CMS"},
    "restore.intro": {
        "tr": "Göç paketlerini (LCMBIAR) HEDEF sisteme yükler. Sıra önemlidir: "
              "iskelet paketi önce gider, klasörler ve yetkiler onunla kurulur; "
              "içerik sonra onların altına oturur.",
        "en": "Promotes migration packages (LCMBIAR) to the TARGET system. "
              "Order matters: the skeleton goes first, creating folders and "
              "rights; content then lands underneath them."},
    "restore.target": {"tr": "Hedef sistem", "en": "Target system"},
    "restore.folder": {"tr": "Paket klasörü:", "en": "Package folder:"},
    "restore.scan": {"tr": "Tara", "en": "Scan"},
    "restore.start": {"tr": "Yükle", "en": "Promote"},
    "restore.stop": {"tr": "Durdur", "en": "Stop"},
    "restore.stopping": {"tr": "Durduruluyor…", "en": "Stopping…"},
    "restore.stop_requested": {
        "tr": "Durdurma istendi — çalışan paket kesiliyor.",
        "en": "Stop requested — interrupting the running package."},
    "restore.overwrite": {
        "tr": "Hedefte aynı nesne varsa üzerine yaz (Override)",
        "en": "Overwrite matching objects on the target (Override)"},
    "restore.found": {"tr": "%d paket · %.1f MB", "en": "%d packages · %.1f MB"},
    "restore.none": {
        "tr": "Bu klasörde .lcmbiar dosyası yok.",
        "en": "No .lcmbiar files in this folder."},
    "restore.no_skeleton": {
        "tr": "⚠ İskelet paketi (00_iskelet…) YOK. Klasörler içerik "
              "paketlerinden türetilecek; hedefte aynı adla elle açılmış bir "
              "klasör varsa ağaç ikiye bölünebilir.",
        "en": "⚠ No skeleton package (00_iskelet…). Folders will be derived "
              "from content packages; if a folder with the same name was "
              "created by hand on the target, the tree may split in two."},
    "restore.col_order": {"tr": "#", "en": "#"},
    "restore.col_file": {"tr": "Dosya", "en": "File"},
    "restore.col_folder": {"tr": "Klasör", "en": "Folder"},
    "restore.col_size": {"tr": "Boyut", "en": "Size"},
    "restore.col_status": {"tr": "Durum", "en": "Status"},
    "restore.confirm_title": {"tr": "Geri yükleme", "en": "Restore"},
    "restore.confirm": {
        "tr": "%d paket '%s' sistemine yüklenecek.\n\nBu HEDEF SİSTEMİ "
              "DEĞİŞTİRİR. Devam edilsin mi?",
        "en": "%d packages will be promoted to '%s'.\n\nThis MODIFIES THE "
              "TARGET SYSTEM. Continue?"},
    "restore.report": {"tr": "Rapor: %s", "en": "Report: %s"},
    "conn.title": {"tr": "CMS bağlantı bilgileri", "en": "CMS connection details"},
    "conn.hint": {
        "tr": "Buraya bir kez girin; hem CMS'ten indirme hem universe içeriği "
              "okuma bu bilgileri kullanır. Sunucu, kullanıcı ve kimlik "
              "doğrulama türü kalıcı ayarlara yazılır — PAROLA DİSKE YAZILMAZ.",
        "en": "Enter once here; both CMS download and universe content reading "
              "use these. Server, user and authentication type are stored "
              "persistently — THE PASSWORD IS NEVER WRITTEN TO DISK."},
    "conn.remember_pass": {
        "tr": "Parolayı bu oturum boyunca hatırla (yalnız bellekte, diske yazılmaz)",
        "en": "Remember password for this session (memory only, never on disk)"},
    "conn.saved": {"tr": "Kayıtlı bağlantı:", "en": "Saved connection:"},
    "conn.none": {"tr": "Henüz bağlantı bilgisi kaydedilmedi.",
                  "en": "No connection details saved yet."},
    "conn.pass_kept": {"tr": "Parola bu oturum için hatırlanıyor.",
                       "en": "Password is remembered for this session."},
    "conn.test": {"tr": "Bağlantıyı Sına", "en": "Test Connection"},
    "conn.saved_list": {"tr": "Kayıtlı bağlantı:", "en": "Saved connection:"},
    "conn.new": {"tr": "＋ Yeni", "en": "＋ New"},
    "conn.delete": {"tr": "🗑 Sil", "en": "🗑 Delete"},
    "conn.delete_confirm": {"tr": "Bu bağlantı kaydı silinsin mi?",
                            "en": "Delete this saved connection?"},
    "conn.count": {"tr": "kayıt", "en": "saved"},
    "conn.pick": {"tr": "Bağlantı:", "en": "Connection:"},
    "conn.pass_only": {
        "tr": "Sunucu ve kullanıcı kayıtlı — yalnızca parolayı girin.",
        "en": "Server and user are saved — enter the password only."},
    "conn.testing": {"tr": "Sınanıyor…", "en": "Testing…"},
    "page.notes": {"tr": "Notlar", "en": "Notes"},
    "page.home_btn": {"tr": "Ana Sayfa", "en": "Home"},

    "tab.objects": {"tr": "  Tüm Nesneler  ", "en": "  All Objects  "},
    "tab.tree": {"tr": "  Rapor Ağacı  ", "en": "  Report Tree  "},
    "tab.universe": {"tr": "  Universe Kullanımı  ", "en": "  Universe Usage  "},

    # -------------------------------------------------------- araç çubuğu
    "toolbar.pick_file": {"tr": "📄 Dosya Seç (.wid / .lcmbiar)",
                          "en": "📄 Select File (.wid / .lcmbiar)"},
    "toolbar.pick_folder": {"tr": "📁 Klasör Seç", "en": "📁 Select Folder"},
    "toolbar.analyze": {"tr": "Analiz Et", "en": "Analyze"},
    "toolbar.reset": {"tr": "Sıfırla", "en": "Reset"},

    # ------------------------------------------------------------- filtreler
    "filter.button": {"tr": "Filtre", "en": "Filter"},
    "chrome.hide": {"tr": "⌃ Üst paneli gizle", "en": "⌃ Hide top panel"},
    "chrome.show": {"tr": "⌄ Üst paneli göster", "en": "⌄ Show top panel"},
    "filter.search_all": {"tr": "Ara (tüm sütunlar):", "en": "Search (all columns):"},

    # -------------------------------------------------------------- kolonlar
    "col.folder": {"tr": "Klasör", "en": "Folder"},
    "col.report": {"tr": "Rapor", "en": "Report"},
    "col.query": {"tr": "Sorgu", "en": "Query"},
    "col.name": {"tr": "Nesne", "en": "Object"},
    "col.qualification": {"tr": "Tür", "en": "Type"},
    "col.universe": {"tr": "Universe", "en": "Universe"},

    # ------------------------------------------------------------- ağaçlar
    "tree.col.main": {"tr": "Rapor / Sorgu / Nesne", "en": "Report / Query / Object"},
    "tree.col.detail": {"tr": "Ayrıntı", "en": "Detail"},
    "tree.uni.main": {"tr": "Universe / Kullanan Rapor", "en": "Universe / Using Report"},
    "tree.uni.count": {"tr": "Nesne Sayısı", "en": "Object Count"},
    "tree.expand_all": {"tr": "⊞ Tümünü Genişlet", "en": "⊞ Expand All"},
    "tree.collapse_all": {"tr": "⊟ Tümünü Daralt", "en": "⊟ Collapse All"},
    "tree.report_tabs": {"tr": "📑 Rapor sekmeleri", "en": "📑 Report tabs"},
    "tree.filters": {"tr": "⚙ Filtreler", "en": "⚙ Filters"},
    "tree.filter_cond": {"tr": "filtre koşulu", "en": "filter condition"},
    "tree.objects_count": {"tr": "nesne", "en": "objects"},
    "tree.queries_count": {"tr": "sorgu", "en": "queries"},
    "tree.usage_count": {"tr": "nesne kullanımı", "en": "object usages"},

    # --------------------------------------------------------- Universe sayfası
    "page.universes": {"tr": "Universe", "en": "Universes"},
    "menu.view.universes": {"tr": "Universe'ler (arşivdeki tanımlar)",
                            "en": "Universes (archive definitions)"},
    "home.universes.title": {"tr": "Universe'ler", "en": "Universes"},
    "home.universes.desc": {
        "tr": "Arşivdeki universe tanımlarını, bağlantılarını\nve CMS klasörlerini görün.",
        "en": "View universe definitions, their connections\nand CMS folders in the archive."},
    "uni.page_hint": {
        "tr": "Üstte arşivdeki universe (.unx) tanımları, altta seçili "
              "universe'ün klasörleri, dimension/measure/attribute/filter "
              "nesneleri ve veri temeli tabloları listelenir. Nesneler ve "
              "tablolar .unx'in içindedir ama şifrelidir; anahtar CMS'te "
              "durduğu için “İçeriği Oku (CMS)” ile bir oturum açmak gerekir "
              "— dosyanın yeniden indirilmesi gerekmez.",
        "en": "The archive's universe (.unx) definitions are listed above; "
              "below are the selected universe's folders, "
              "dimension/measure/attribute/filter objects and data foundation "
              "tables. Objects and tables live inside the .unx but are "
              "encrypted; the key is held by the CMS, so open a session with "
              "“Read Content (CMS)” — no re-download is needed."},
    "uni.count": {"tr": "universe", "en": "universes"},
    "uni.conn_count": {"tr": "bağlantı", "en": "connections"},
    "uni.none": {"tr": "Bu analizde universe bulunamadı.",
                 "en": "No universes found in this analysis."},
    "uni.export": {"tr": "⬇ CSV", "en": "⬇ CSV"},
    "unicol.name": {"tr": "Universe", "en": "Universe"},
    "unicol.folder": {"tr": "CMS Klasörü", "en": "CMS Folder"},
    "unicol.connections": {"tr": "Bağlantı", "en": "Connection"},
    "unicol.df": {"tr": "Veri Temeli", "en": "Data Foundation"},
    "unicol.owner": {"tr": "Sahibi", "en": "Owner"},
    "unicol.updated": {"tr": "Güncelleme", "en": "Updated"},
    "unicol.size": {"tr": "Boyut", "en": "Size"},
    "unicol.cuid": {"tr": "CUID", "en": "CUID"},
    "unicol.desc": {"tr": "Açıklama", "en": "Description"},
    "tab.universes": {"tr": "  Universe'ler  ", "en": "  Universes  "},
    "tab.schema": {"tr": "  Şema Diyagramı  ", "en": "  Schema Diagram  "},
    "tab.df": {"tr": "  Data Foundation  ", "en": "  Data Foundation  "},
    "df.master": {"tr": "Master View", "en": "Master View"},
    "df.views": {"tr": "görünüm", "en": "views"},
    "df.empty": {"tr": "Bu görünümde tablo yok.", "en": "No tables in this view."},
    "df.no_def": {"tr": "Bu tablonun tanımı okunamadı.",
                  "en": "This table's definition was not read."},
    "df.calculated": {"tr": "hesaplanan", "en": "calculated"},
    "df.cartesian": {"tr": "kartezyen çarpıma izinli",
                     "en": "cartesian product allowed"},
    "df.multisql": {"tr": "çoklu SQL", "en": "multiple SQL"},
    "df.columns": {"tr": "Kolonlar:", "en": "Columns:"},
    "df.cols_all": {"tr": "Tüm kolonlar", "en": "All columns"},
    "df.cols_keys": {"tr": "Yalnız anahtarlar", "en": "Keys only"},
    "df.cols_none": {"tr": "Kolonsuz", "en": "No columns"},
    "df.export": {"tr": "⬆ Dışa", "en": "⬆ Export"},
    "df.export_title": {"tr": "Data Foundation Dışa Aktar",
                        "en": "Export Data Foundation"},
    "df.inherited": {
        "tr": "kolon/anahtar bilgisi kaynak tablodan devralındı",
        "en": "columns/keys inherited from the aliased table"},
    "df.need_content": {
        "tr": "Data foundation görünümleri için universe içeriği okunmalı: "
              "Universe'ler sayfasında “🔓 İçeriği Oku (CMS)”. IDT'deki tablo "
              "konumları ancak o zaman gelir.",
        "en": "Data foundation views need universe content: use “🔓 Read Content "
              "(CMS)” on the Universes page. IDT table positions arrive only then."},
    "menu.view.schema": {"tr": "Şema Diyagramı", "en": "Schema Diagram"},
    "schema.universe": {"tr": "Universe:", "en": "Universe:"},
    "schema.context": {"tr": "Context:", "en": "Context:"},
    "schema.all_contexts": {"tr": "(tümü)", "en": "(all)"},
    "schema.show_cols": {"tr": "Kolonları göster", "en": "Show columns"},
    "schema.export": {"tr": "⬇ Mermaid", "en": "⬇ Mermaid"},
    "schema.autosort": {"tr": "⇄ Otomatik Düzenle", "en": "⇄ Auto Arrange"},
    "menu.file.export_dict": {"tr": "Veri Sözlüğü (Word)…",
                              "en": "Data Dictionary (Word)…"},
    "menu.file.export_migration": {"tr": "Göç Envanteri (Power BI / Tableau)…",
                                   "en": "Migration Inventory (Power BI / Tableau)…"},
    "dlg.save_migration": {"tr": "Göç envanterini kaydet",
                           "en": "Save the migration inventory"},
    "dlg.migration_running": {"tr": "Göç envanteri hazırlanıyor…",
                              "en": "Building the migration inventory…"},
    "dlg.migration_saved": {"tr": "Göç envanteri kaydedildi:",
                            "en": "Migration inventory saved:"},
    "dlg.migration_error": {"tr": "Göç envanteri yazılamadı:",
                            "en": "Could not write the migration inventory:"},
    "dlg.save_dict": {"tr": "Veri sözlüğünü kaydet",
                      "en": "Save the data dictionary"},
    "dlg.dict_running": {"tr": "Veri sözlüğü hazırlanıyor…",
                         "en": "Building the data dictionary…"},
    "dlg.dict_saved": {"tr": "Veri sözlüğü kaydedildi:",
                       "en": "Data dictionary saved:"},
    "dlg.dict_error": {"tr": "Veri sözlüğü yazılamadı:",
                       "en": "Could not write the data dictionary:"},
    "dlg.dict_no_model": {
        "tr": "Not: PowerDesigner modeli yüklü olmadığı için iş açıklamaları "
              "girmedi. Etki Analizi ▸ Model sekmesinden model yükleyip yeniden "
              "üretirseniz sözlük kolonların iş anlamını da anlatır.",
        "en": "Note: no PowerDesigner model was loaded, so business descriptions "
              "are missing. Load one from Impact ▸ Model and export again."},
    "menu.file.export_uni": {"tr": "Universe + Şema Dışa Aktar…",
                             "en": "Export Universes + Schema…"},
    "menu.file.import_uni": {"tr": "Universe + Şema İçe Aktar…",
                             "en": "Import Universes + Schema…"},
    "uni.export_all": {"tr": "Universe + Şema Dışa Aktar",
                       "en": "Export Universes + Schema"},
    "uni.export_btn": {"tr": "⬆ Dışa", "en": "⬆ Export"},
    "uni.import_btn": {"tr": "⬇ İçe", "en": "⬇ Import"},
    "uni.import": {"tr": "Universe + Şema İçe Aktar",
                   "en": "Import Universes + Schema"},
    "uni.file_type": {"tr": "Universe/Şema dosyası", "en": "Universe/Schema file"},
    "uni.with_schema": {"tr": "tanesinde şema var", "en": "with schema"},
    "uni.imported_new": {"tr": "yeni", "en": "new"},
    "uni.imported_upd": {"tr": "güncellendi", "en": "updated"},
    "uni.import_failed": {"tr": "Dosya okunamadı:", "en": "Could not read file:"},
    "uni.import_wrong": {
        "tr": "Bu dosya bir universe/şema dışa aktarımı değil. "
              "Uygulamadan “Universe + Şema Dışa Aktar” ile üretilmiş bir "
              ".wiuni dosyası seçin.",
        "en": "This file is not a universe/schema export. Choose a .wiuni file "
              "produced by “Export Universes + Schema”."},
    "schema.empty": {"tr": "Çizilecek tablo yok.", "en": "No tables to draw."},
    "schema.more": {"tr": "kolon daha", "en": "more columns"},
    "schema.pick_table": {"tr": "Ayrıntı için bir tabloya tıklayın",
                          "en": "Click a table for details"},
    "schema.field": {"tr": "Alan / Kolon", "en": "Field / Column"},
    "schema.grp_table": {"tr": "Tablo", "en": "Table"},
    "schema.kind": {"tr": "Tür", "en": "Kind"},
    "schema.alias_of": {"tr": "Alias kaynağı", "en": "Alias of"},
    "schema.pk": {"tr": "Birincil anahtar", "en": "Primary key"},
    "schema.expression": {"tr": "Türetilmiş SQL", "en": "Derived SQL"},
    "schema.hidden": {"tr": "gizli", "en": "hidden"},
    "schema.joins": {"tr": "Join'ler", "en": "Joins"},
    "schema.shortcut": {"tr": "kısayol join", "en": "shortcut join"},
    "schema.with_pk": {"tr": "tabloda PK", "en": "tables with PK"},
    "schema.need_content": {
        "tr": "Şema için universe içeriği okunmalı: Universe'ler sayfasında "
              "“🔓 İçeriği Oku (CMS)”. Tablolar, join'ler ve birincil anahtarlar "
              "ancak o zaman gelir.",
        "en": "Schema needs universe content: use “🔓 Read Content (CMS)” on the "
              "Universes page. Tables, joins and primary keys arrive only then."},
    "uni.read_content": {"tr": "🔓 İçeriği Oku (CMS)",
                         "en": "🔓 Read Content (CMS)"},
    "uni.env_missing": {
        "tr": "Universe içeriğini okumak için gereken bileşenler eksik.",
        "en": "Components required to read universe content are missing."},
    "uni.filled": {"tr": "universe'ün içeriği okundu.",
                   "en": "universes had their content read."},
    "uni.list_title": {"tr": "Universe'ler", "en": "Universes"},
    "uni.hide_list": {"tr": "◧ Listeyi gizle", "en": "◧ Hide list"},
    "uni.show_list": {"tr": "◨ Listeyi göster", "en": "◨ Show list"},
    "uni.search_ph": {"tr": "Ara: ad ya da klasör…",
                      "en": "Search: name or folder…"},
    "uni.objcount": {"tr": "Nesne", "en": "Objects"},
    "uni.matched": {"tr": "eşleşme", "en": "matched"},
    "uni.content_read": {"tr": "içeriği okundu", "en": "content read"},
    "unidet.tab_info": {"tr": "  Bilgi  ", "en": "  Info  "},
    "unidet.tab_list": {"tr": "  Liste  ", "en": "  List  "},
    "unidet.col_field": {"tr": "Alan", "en": "Field"},
    "unidet.col_value": {"tr": "Değer", "en": "Value"},
    "unidet.find": {"tr": "Bul:", "en": "Find:"},
    "unidet.matched": {"tr": "eşleşme", "en": "matched"},
    "unidet.status": {"tr": "Durum", "en": "Status"},
    "unidet.status_read": {"tr": "✔ İçerik okundu", "en": "✔ Content read"},
    "unidet.status_locked": {"tr": "🔒 İçerik okunmadı (CMS gerekir)",
                             "en": "🔒 Content not read (CMS required)"},
    "unidet.from_cms": {"tr": "CMS'ten çekildi", "en": "fetched from CMS"},

    # ------------------------------------------- universe içerik (detay panel)
    "unidet.pick": {"tr": "Nesnelerini görmek için yukarıdan bir universe seçin",
                    "en": "Select a universe above to see its objects"},
    "unidet.tab_objects": {"tr": "  Nesneler  ", "en": "  Objects  "},
    "unidet.tab_tables": {"tr": "  Tablolar / Kolonlar  ",
                          "en": "  Tables / Columns  "},
    "unidet.col_object": {"tr": "Klasör / Nesne", "en": "Folder / Object"},
    "unidet.col_kind": {"tr": "Tür", "en": "Kind"},
    "unidet.col_dtype": {"tr": "Veri Tipi", "en": "Data Type"},
    "unidet.col_aggr": {"tr": "Agregasyon", "en": "Aggregation"},
    "unidet.col_sql": {"tr": "SELECT / WHERE", "en": "SELECT / WHERE"},
    "unidet.col_flags": {"tr": "Notlar", "en": "Notes"},
    "unidet.f_result": {"tr": "sonuç", "en": "result"},
    "unidet.f_cond": {"tr": "koşul", "en": "filter"},
    "unidet.f_sort": {"tr": "sıralama", "en": "sort"},
    "unidet.f_mandatory": {"tr": "zorunlu", "en": "mandatory"},
    "unidet.f_on_universe": {"tr": "universe'e uygulı", "en": "on universe"},
    "unidet.f_on_lov": {"tr": "LOV'a uygulı", "en": "on LOV"},
    "unidet.grp_settings": {"tr": "Universe Ayarları", "en": "Universe Settings"},
    "unidet.set_rows": {"tr": "Satır sınırı", "en": "Row limit"},
    "unidet.set_rows_limited": {"tr": "Sınırlı", "en": "Limited"},
    "unidet.set_unlimited": {"tr": "Sınırsız", "en": "Unlimited"},
    "unidet.set_time": {"tr": "Süre sınırı", "en": "Time limit"},
    "unidet.set_subq": {"tr": "Alt sorguya izin", "en": "Subqueries allowed"},
    "unidet.set_combq": {"tr": "Birleşik sorguya izin",
                         "en": "Combined queries allowed"},
    "unidet.set_views": {"tr": "Görünümler", "en": "Views"},
    "unidet.grp_params": {"tr": "İstemler (Parametreler)",
                          "en": "Prompts (Parameters)"},
    "unidet.prompted": {"tr": "kullanıcıya sorulur", "en": "prompts the user"},
    "unidet.multi": {"tr": "çok değerli", "en": "multi-value"},
    "unidet.list_only": {"tr": "yalnız listeden", "en": "list only"},
    "unidet.grp_lovs": {"tr": "Değer Listeleri (LOV)", "en": "Lists of Values"},
    "unidet.grp_nav": {"tr": "Gezinme Yolları (hiyerarşi)",
                       "en": "Navigation Paths (hierarchies)"},
    "unidet.grp_agg": {"tr": "Toplama Uyumsuzlukları",
                       "en": "Aggregate Incompatibilities"},
    "unidet.col_table": {"tr": "Tablo / Kolon", "en": "Table / Column"},
    "unidet.tables": {"tr": "tablo", "en": "tables"},
    "unidet.columns": {"tr": "kolon", "en": "columns"},
    "unidet.no_content": {"tr": "içerik henüz okunmadı",
                          "en": "content not read yet"},
    "unidet.locked": {
        "tr": "Universe içeriği şifreli. Anahtar dosyada değil CMS'te "
              "saklanıyor; açmak için yukarıdaki “İçeriği Oku (CMS)” "
              "düğmesiyle bir CMS oturumu açın. Dosyanın yeniden indirilmesi "
              "gerekmez.",
        "en": "Universe content is encrypted. The key is stored in the CMS, "
              "not in the file; open a CMS session with the “Read Content "
              "(CMS)” button above. The file does not need re-downloading."},

    # ------------------------------------------- universe içerik okuma penceresi
    "unidlg.title": {"tr": "Universe İçeriğini Oku",
                     "en": "Read Universe Content"},
    "unidlg.header": {"tr": "Universe nesneleri ve tabloları CMS oturumuyla açılır",
                      "en": "Universe objects and tables are unlocked with a CMS session"},
    "unidlg.why": {
        "tr": "Universe'ün tüm tanımı arşivdeki .unx dosyasının içindedir — bu "
              "yüzden universe'ler başka ortamlara aktarılabiliyor. Ancak "
              ".dfx/.blx akışları şifrelidir ve dosya anahtarın kendisini "
              "değil yalnızca bir anahtar kimliği taşır; asıl anahtar CMS'te "
              "durur. Bu yüzden bir CMS oturumu gerekir. Dosya YENİDEN "
              "İNDİRİLMEZ: elinizdeki .unx yerel olarak açılır.",
        "en": "The universe's full definition lives inside the .unx in the "
              "archive — that is why universes can be moved between "
              "environments. But the .dfx/.blx streams are encrypted and the "
              "file carries only a key ID, not the key itself; the real key "
              "lives in the CMS. Hence a CMS session is required. The file is "
              "NOT re-downloaded: your local .unx is opened in place."},
    "unidlg.selected": {"tr": "universe okunacak", "en": "universes will be read"},
    "unidlg.scope": {"tr": "  Kapsam  ", "en": "  Scope  "},
    "unidlg.scope_all": {"tr": "Arşivdeki tüm universe'ler",
                         "en": "All universes in the archive"},
    "unidlg.scope_one": {"tr": "Yalnız seçili universe",
                         "en": "Only the selected universe"},
    "unidlg.scope_none": {"tr": "Yalnız seçili universe (listeden bir satır seçin)",
                          "en": "Only the selected universe (pick a row first)"},
    "unidlg.start": {"tr": "🔓 Oku", "en": "🔓 Read"},
    "unidlg.running": {"tr": "Okunuyor…", "en": "Reading…"},
    "unidlg.extracted": {"tr": "universe diske çıkarıldı",
                         "en": "universes extracted to disk"},
    "unidlg.extract_fail": {"tr": "Çıkarılamadı:", "en": "Could not extract:"},
    "unidlg.skip": {"tr": "Atlandı (arşiv bilgisi yok)",
                    "en": "Skipped (no archive info)"},
    "unidlg.nothing": {"tr": "Okunabilecek universe dosyası çıkarılamadı.",
                       "en": "No universe file could be extracted."},
    "unidlg.failed": {"tr": "Universe içeriği okunamadı.",
                      "en": "Universe content could not be read."},

    # ------------------------------------------------------ universe envanteri
    "uni.inventory": {"tr": "Arşivdeki Universe'ler",
                      "en": "Universes in Archive"},
    "uni.encrypted_note": {
        "tr": "içerik şifreli — tablo/kolon okunamaz",
        "en": "content encrypted — tables/columns unreadable"},
    "uni.data_foundation": {"tr": "Veri temeli", "en": "Data foundation"},
    "uni.connections": {"tr": "Veri Bağlantıları", "en": "Data Connections"},

    # ----------------------------------------------------------------- notlar
    "notes.empty": {"tr": "Uyarı/not yok.", "en": "No warnings or notes."},

    # -------------------------------------------------------------- durum
    "status.ready": {"tr": "Bir dosya veya klasör seçip 'Analiz Et'e basın.",
                     "en": "Select a file or folder, then click 'Analyze'."},
    "status.selected": {"tr": "Seçildi. Çözümlemek için 'Analiz Et'e basın.",
                        "en": "Selected. Click 'Analyze' to process."},
    "status.analyzing": {"tr": "Çözümleniyor…", "en": "Analyzing…"},
    "status.showing": {"tr": "nesne gösteriliyor.", "en": "objects shown."},
    "status.error": {"tr": "Hata.", "en": "Error."},
    "status.settings_updated": {"tr": "Ayarlar güncellendi.",
                                "en": "Settings updated."},
    "status.downloading": {"tr": "İndiriliyor…", "en": "Downloading…"},

    # -------------------------------------------------------------- özet
    "summary.reports": {"tr": "rapor", "en": "reports"},
    "summary.queries": {"tr": "sorgu", "en": "queries"},
    "summary.universes": {"tr": "universe", "en": "universes"},
    "summary.objects": {"tr": "nesne", "en": "objects"},
    "summary.dimensions": {"tr": "dimension", "en": "dimensions"},
    "summary.measures": {"tr": "measure", "en": "measures"},

    # -------------------------------------------------------------- diyaloglar
    "dlg.pick_file": {"tr": "WebI dosyası seçin", "en": "Select WebI file"},
    "dlg.pick_folder": {"tr": ".wid / .biar / .lcmbiar dosyalarının olduğu klasörü seçin",
                        "en": "Select folder containing .wid / .biar / .lcmbiar files"},
    "dlg.no_path": {"tr": "Lütfen önce bir dosya veya klasör seçin.",
                    "en": "Please select a file or folder first."},
    "dlg.path_missing": {"tr": "Yol bulunamadı:", "en": "Path not found:"},
    "dlg.nothing_export": {"tr": "Aktarılacak nesne yok.", "en": "Nothing to export."},
    "dlg.save_excel": {"tr": "Excel olarak kaydet", "en": "Save as Excel"},
    "dlg.save_csv": {"tr": "CSV olarak kaydet", "en": "Save as CSV"},
    "dlg.excel_saved": {"tr": "Excel kaydedildi:", "en": "Excel saved:"},
    "dlg.csv_saved": {"tr": "CSV kaydedildi:", "en": "CSV saved:"},
    "dlg.new_project_confirm": {
        "tr": "Yeni proje açılsın mı? Mevcut analiz temizlenecek.",
        "en": "Start a new project? The current analysis will be cleared."},
    "dlg.save_project": {"tr": "Projeyi kaydet", "en": "Save project"},
    "dlg.open_project": {"tr": "Proje aç", "en": "Open project"},
    "dlg.project_type": {"tr": "WebI Analiz Projesi", "en": "WebI Analysis Project"},
    "dlg.all_files": {"tr": "Tüm dosyalar", "en": "All files"},
    "dlg.project_saved": {"tr": "Proje kaydedildi:", "en": "Project saved:"},
    "dlg.project_opened": {"tr": "Proje açıldı:", "en": "Project opened:"},
    "dlg.project_save_failed": {"tr": "Proje kaydedilemedi:",
                                "en": "Could not save project:"},
    "dlg.project_open_failed": {"tr": "Proje açılamadı:",
                                "en": "Could not open project:"},
    "dlg.project_no_analysis": {
        "tr": "Projede kayıtlı analiz yok. Kaynak yol yeniden analiz edilsin mi?",
        "en": "No saved analysis in project. Re-analyze the source path?"},
    "dlg.analysis_load_failed": {"tr": "Kayıtlı analiz yüklenemedi:",
                                 "en": "Could not load saved analysis:"},
    "dlg.share_placeholder": {"tr": "Paylaş özelliği henüz hazır değil (yer tutucu).",
                              "en": "Share is not implemented yet (placeholder)."},
    "dlg.rename_pick": {"tr": "Yeniden adlandırılacak dosyayı seçin",
                        "en": "Select the file to rename"},
    "dlg.rename_prompt": {"tr": "Yeni dosya adı:", "en": "New file name:"},
    "dlg.rename_exists": {"tr": "Bu adda bir dosya zaten var.",
                          "en": "A file with that name already exists."},
    "dlg.renamed": {"tr": "Yeniden adlandırıldı:", "en": "Renamed:"},
    "dlg.rename_failed": {"tr": "Yeniden adlandırılamadı:", "en": "Could not rename:"},
    "dlg.analysis_error": {"tr": "Çözümleme sırasında hata:",
                           "en": "Error during analysis:"},
    "dlg.excel_error": {"tr": "Excel hatası:", "en": "Excel error:"},
    "dlg.csv_error": {"tr": "CSV hatası:", "en": "CSV error:"},

    # ----------------------------------------------------------------- CMS
    "cms.title": {"tr": "CMS'ten LCMBIAR İndir (Promotion Management)",
                  "en": "Download LCMBIAR from CMS (Promotion Management)"},
    "cms.subtitle": {
        "tr": "Raporlar lcm_cli.bat ile LCMBIAR olarak dışa aktarılır. Her seçili "
              "klasör için AYRI bir .lcmbiar üretilir (BO'yu tek büyük işle "
              "yormamak için). Sonra 'Analiz et' ile hepsi birden çözümlenir.",
        "en": "Reports are exported as LCMBIAR via lcm_cli.bat. A SEPARATE "
              ".lcmbiar is produced for each selected folder (to avoid "
              "overloading BO with one huge job). Then analyze them all at once."},
    "cms.host": {"tr": "CMS Sunucu (host:port):", "en": "CMS Server (host:port):"},
    "cms.user": {"tr": "Kullanıcı:", "en": "User:"},
    "cms.password": {"tr": "Parola:", "en": "Password:"},
    "cms.auth": {"tr": "Kimlik doğrulama:", "en": "Authentication:"},
    "cms.test": {"tr": "Bağlantıyı Test Et", "en": "Test Connection"},
    "cms.testing": {"tr": "Test ediliyor…", "en": "Testing…"},
    "cms.target": {"tr": "Hedef klasör:", "en": "Target folder:"},
    "cms.pick_target": {"tr": "Raporların indirileceği klasörü seçin",
                        "en": "Select the folder to download reports into"},
    "cms.top_limit": {"tr": "Sorgu limiti (TOP):", "en": "Query limit (TOP):"},
    "cms.unlimited": {"tr": "Sınırsız", "en": "Unlimited"},
    "cms.deps": {"tr": "Bağımlılıkları dahil et (universe/connection)",
                 "en": "Include dependencies (universe/connection)"},
    "cms.deps_hint": {
        "tr": "Kapalı tut: dosyalar çok daha küçük olur; nesne analizi için "
              "bağımlılıklar gerekmez.",
        "en": "Keep off: files are much smaller; dependencies are not needed "
              "for object analysis."},
    "cms.folders_title": {"tr": "İndirilecek klasörler", "en": "Folders to download"},
    "cms.fetch_folders": {"tr": "Klasörleri Getir", "en": "Fetch Folders"},
    "cms.folders_hint": {
        "tr": "Hiç seçmezseniz TÜM raporlar indirilir. Bir üst klasörü seçmek "
              "alt klasörleri de kapsar.",
        "en": "If none selected, ALL reports are downloaded. Selecting a parent "
              "folder includes its sub-folders."},
    "cms.col_folder": {"tr": "Klasör", "en": "Folder"},
    "cms.col_reports": {"tr": "Rapor", "en": "Reports"},
    "cms.select_all": {"tr": "Tümünü Seç", "en": "Select All"},
    "cms.clear_sel": {"tr": "Seçimi Temizle", "en": "Clear Selection"},
    # Dört yöntemden biri hiçbir şey indirmiyor (doğrudan göç); başlık
    # "İndirme yöntemi" derse o seçenek orada aranmaz.
    "cms.method": {"tr": "  Yöntem  ", "en": "  Method  "},
    "cms.method_direct": {"tr": "Doğrudan indirme  (önerilen)",
                          "en": "Direct download  (recommended)"},
    "cms.method_direct_hint": {
        "tr": "Her raporun .wid dosyası CMS'ten doğrudan alınır; Promotion "
              "Manager job'u kurulmaz. ARTIMLIDIR: ikinci koşuda yalnız değişen "
              "raporlar iner. Kesilirse kaldığı yerden devam eder. Zamanlanmış "
              "rapor kopyaları (instance) indirilmez.",
        "en": "Each report's .wid file is fetched directly; no Promotion Manager "
              "job. INCREMENTAL: a second run only fetches changed reports."},
    "cms.method_lcm": {"tr": "Promotion Manager (LCMBIAR)",
                       "en": "Promotion Manager (LCMBIAR)"},
    "cms.method_lcm_hint": {
        "tr": "Sunucuda bir promotion job kurulur ve tek bir .lcmbiar üretilir. "
              "Daha yavaştır ve artımlı değildir; ölçülen bir örnekte arşivin "
              "%68'i raporların içinde saklı SONUÇ VERİSİYDİ — analiz için "
              "gereksiz. Yalnız lcm_cli.bat gerektiren durumlarda ya da "
              "bağımlılıkları (universe, bağlantı) da paketlemek istediğinizde "
              "seçin.",
        "en": "Creates a promotion job on the server and produces one .lcmbiar. "
              "Slower and not incremental; in one measured sample 68% of the "
              "archive was saved report DATA, useless for analysis."},
    "cms.method_goc": {"tr": "Göç paketleri — her klasör için ayrı LCMBIAR",
                       "en": "Migration packages — one LCMBIAR per folder"},
    "cms.method_goc_hint": {
        "tr": "Bir BO ortamını başka bir ortama taşımak için. Klasör ağacının "
              "tamamı okunur, içinde doğrudan nesne olan HER klasör için ayrı "
              "bir .lcmbiar üretilir: universe'ler, bağlantılar, yetkiler, "
              "kullanıcı grupları, erişim seviyeleri ve yinelenen zamanlamalar "
              "paketin içindedir. Paketler hedefe import sırasıyla numaralanır "
              "(00_iskelet önce). Kesilirse kaldığı yerden devam eder; ne "
              "gittiği ve ne kaldığı GOC-RAPORU.md'ye yazılır.",
        "en": "For moving one BO environment to another. Reads the whole folder "
              "tree and produces one .lcmbiar per folder that holds objects, "
              "with universes, rights, groups and recurring schedules inside. "
              "Packages are numbered in import order; resumable."},
    "cms.stop": {"tr": "Durdur", "en": "Stop"},
    "cms.stopping": {"tr": "Durduruluyor…", "en": "Stopping…"},
    "cms.stop_requested": {
        "tr": "Durdurma istendi — çalışan paket kesiliyor, yarım dosya "
              "silinecek. Kalanlar 'iptal' işaretlenir; aynı komutla "
              "kaldığı yerden devam edebilirsin.",
        "en": "Stop requested — the running package is being terminated and "
              "its partial file deleted. The rest are marked cancelled; "
              "re-running resumes where it left off."},
    "cms.plan_target": {
        "tr": "Bu plan HEDEF sisteme yazar: %s  ·  %s",
        "en": "This plan WRITES to the target system: %s  ·  %s"},
    "cms.plan_overwrite_on": {
        "tr": "hedefte var olan nesnelerin ÜZERİNE YAZILIR",
        "en": "existing objects on the target WILL BE OVERWRITTEN"},
    "cms.plan_overwrite_off": {
        "tr": "var olan nesnelere dokunulmaz (üzerine yazma kapalı)",
        "en": "existing objects are left alone (overwrite is off)"},
    "cms.same_system": {
        "tr": "Kaynak ile hedef AYNI sistem görünüyor:\n\n%s\n\nBu, sistemin "
              "kendi üzerine yazılması demektir. Bilerek mi yapıyorsunuz?",
        "en": "Source and target look like the SAME system:\n\n%s\n\nThis "
              "means writing the system onto itself. Is that intended?"},
    "cms.plan_title": {"tr": "Göç planı — onayınızı bekliyor",
                       "en": "Migration plan — waiting for your approval"},
    "cms.plan_summary": {"tr": "%d paket üretilecek · toplam %d nesne",
                         "en": "%d packages will be produced · %d objects"},
    "cms.plan_orphans": {"tr": "%d köksüz nesne",
                         "en": "%d orphan objects"},
    "cms.plan_col_file": {"tr": "Dosya", "en": "File"},
    "cms.plan_col_folder": {"tr": "CMS klasörü", "en": "CMS folder"},
    "cms.plan_col_count": {"tr": "Nesne", "en": "Objects"},
    "cms.plan_skipped": {"tr": "%d sistem klasörü taşınmıyor "
                               "(içinde rapor olanlar hariç)",
                         "en": "%d system folders skipped "
                               "(those holding reports are kept)"},
    "cms.plan_hint": {
        "tr": "Paketler hedefe bu sırayla import edilmeli; 00_iskelet önce "
              "gelir çünkü klasör ağacını, grupları ve üst düzey yetkileri o "
              "kurar. İş kesilirse aynı komutla kaldığı yerden devam eder.",
        "en": "Import the packages in this order; 00_iskelet goes first "
              "because it creates the folder tree, groups and top-level "
              "rights. If the run is interrupted it resumes where it left."},
    "cms.plan_start": {"tr": "Başlat", "en": "Start"},
    "cms.plan_cancel": {"tr": "Vazgeç", "en": "Cancel"},
    "cms.plan_save": {"tr": "Planı kaydet…", "en": "Save plan…"},
    # --- plan ekranı: satır seçimi -------------------------------------
    "cms.plan_col_pick": {"tr": "Al", "en": "Take"},
    "cms.plan_col_type": {"tr": "Tür", "en": "Type"},
    "cms.plan_type_system": {"tr": "Sistem", "en": "System"},
    "cms.plan_type_personal": {"tr": "Kişisel", "en": "Personal"},
    "cms.plan_all": {"tr": "Tümünü al", "en": "Take all"},
    "cms.plan_none": {"tr": "Hiçbirini alma", "en": "Take none"},
    "cms.plan_drop_system": {"tr": "Sistem klasörlerini çıkar",
                             "en": "Drop system folders"},
    "cms.plan_drop_personal": {"tr": "Kişisel klasörleri çıkar",
                               "en": "Drop personal folders"},
    "cms.plan_filter": {"tr": "Süz", "en": "Filter"},
    "cms.plan_selected": {"tr": "%d paket seçili · %d nesne"
                                " (toplam %d paket · %d nesne)",
                          "en": "%d packages selected · %d objects"
                                " (of %d packages · %d objects)"},
    "cms.plan_nothing_picked": {
        "tr": "Hiçbir paket seçili değil — alınacak bir şey yok.",
        "en": "No package selected — there is nothing to take."},
    "cms.plan_system_hint": {
        "tr": "«Sistem» işaretli satırlar normalde taşınmaz; içlerinde gerçek "
              "rapor bulunduğu için listeye girdiler. ~WebIntelligence, "
              "kullanıcıların kişisel klasöründe WebI'nin kendi kendine "
              "sakladığı taslak/kurtarma kopyalarıdır — hedefe taşımanın "
              "faydası yoktur.",
        "en": "Rows marked «System» are normally skipped; they are listed "
              "because they hold real reports. ~WebIntelligence holds the "
              "draft/recovery copies Web Intelligence saves by itself inside "
              "each user's personal folder — there is no value in moving "
              "them."},
    "cms.plan_cancelled": {"tr": "Plan onaylanmadı — hiçbir şey indirilmedi.",
                           "en": "Plan not approved — nothing was downloaded."},
    "cms.goc_skeleton": {"tr": "İskelet paketi üret (klasör ağacı + gruplar + yetkiler)",
                         "en": "Create skeleton package (tree + groups + rights)"},
    "cms.goc_schedules": {
        "tr": "Yinelenen zamanlamaları sorguya da yaz "
              "(kapalıyken de bağımlılık olarak paketlenirler)",
        "en": "Also list recurring schedules in the query "
              "(they are packaged as dependencies even when off)"},
    "cms.goc_system": {
        "tr": "Sistem klasörlerini de paketle (LCM, Probes, Inboxes, Temporary Storage…)",
        "en": "Include system folders (LCM, Probes, Inboxes, Temporary Storage…)"},
    "cms.goc_chunk": {"tr": "Paket başına en çok nesne:",
                      "en": "Max objects per package:"},
    "cms.goc_hint": {
        "tr": "İskelet paketi hedefte ÖNCE import edilmeli: klasör yapısını, "
              "grupları ve üst düzey yetkileri o kurar, içerik paketleri ancak "
              "ondan sonra doğru yere ve doğru miras zincirine iner. Paket "
              "başına sınır büyük klasörleri parçalara böler; 0 = bölme.",
        "en": "Import the skeleton package FIRST: it creates the folder "
              "structure, groups and top-level rights."},
    # --- doğrudan hedefe göç (yerele dosya inmeden) --------------------
    "cms.method_gocd": {
        "tr": "Doğrudan göç — kaynaktan hedef CMS'e taşı (dosya üretilmez)",
        "en": "Direct migration — move source to target CMS (no files)"},
    "cms.method_gocd_hint": {
        "tr": "Yukarıdakiyle aynı planı kurar ama LCMBIAR ÜRETMEZ: lcm_cli "
              "nesneleri kaynaktan okuyup doğrudan hedefe yazar, bu makinenin "
              "diski şişmez. Paketler sırayla, parça parça gider; her parça "
              "bittiğinde kaydedilir, iş kesilirse aynı düğmeyle kaldığı "
              "paketten devam eder. 00_iskelet önce gider ve düşerse "
              "kalanlara başlanmaz. Karşılığında elinizde yeniden "
              "kullanılabilir bir paket kalmaz ve iş yarıda kalırsa hedefe "
              "kısmen yazılmış olur; kaynak ile hedefin aynı anda erişilebilir "
              "olması gerekir.",
        "en": "Builds the same plan but produces NO LCMBIAR: lcm_cli reads "
              "from the source and writes straight to the target, so this "
              "machine's disk does not fill up. Packages go one at a time and "
              "each is recorded when it lands, so an interrupted run resumes "
              "from the package it stopped at. 00_iskelet goes first and the "
              "rest are skipped if it fails. In exchange you keep no reusable "
              "package, an interrupted run leaves the target partly written, "
              "and both systems must be reachable at the same time."},
    "cms.goc_target": {
        "tr": "Yerele indirme — doğrudan hedef CMS'e taşı",
        "en": "Do not download — promote straight to the target CMS"},
    "cms.goc_target_hint": {
        "tr": "Nesnelerin YAZILACAĞI sistem. Promotion job da burada oluşur: "
              "gerçek bir yükseltmede lcm_cli yeni sürümün sunucusunda bulunur "
              "ve göç üst sürümün Promotion Management'ı ile yapılır. Parola "
              "komut satırına yazılmaz, geçici dosya iş biter bitmez silinir.",
        "en": "The system objects are WRITTEN to. The promotion job is created "
              "here too: in a real upgrade lcm_cli lives on the newer "
              "system and the move is driven by its Promotion Management. The "
              "password never reaches a command line and the temporary file is "
              "deleted as soon as the job ends."},
    "cms.goc_thost": {"tr": "Hedef CMS", "en": "Target CMS"},
    "cms.goc_tuser": {"tr": "Kullanıcı", "en": "User"},
    "cms.goc_tpass": {"tr": "Parola", "en": "Password"},
    "cms.goc_tauth": {"tr": "Kimlik", "en": "Auth"},
    "cms.goc_overwrite": {"tr": "Hedefte varsa üstüne yaz",
                          "en": "Overwrite if it exists on the target"},
    "cms.goc_need_target": {
        "tr": "Doğrudan göç için hedef CMS ve kullanıcı zorunludur.",
        "en": "Direct promotion needs a target CMS and user."},
    "cms.goc_dropped": {"tr": "%d paket plan ekranında elendi.",
                        "en": "%d packages were dropped on the plan screen."},
    "cms.plan_only": {"tr": "Klasör / nesne analizi",
                      "en": "Folder / object analysis"},
    "cms.plan_only_hint": {
        "tr": "Hiçbir şey indirmeden CMS'i tarar ve planı gösterir.",
        "en": "Scans the CMS and shows the plan without downloading anything."},
    "cms.settings": {"tr": "Ayarlar", "en": "Settings"},
    "cms.log_save": {"tr": "Kaydet…", "en": "Save…"},
    "cms.log_wrap": {"tr": "Satırı kaydır", "en": "Wrap lines"},
    "cms.log_empty": {"tr": "İş kaydı boş.", "en": "The job log is empty."},
    "cms.goc_reading_tree": {"tr": "Klasör ağacı okunuyor (tüm CMS)…",
                             "en": "Reading folder tree (whole CMS)…"},
    "cms.goc_planned": {"tr": "%d paket planlandı, %d nesne.",
                        "en": "%d packages planned, %d objects."},
    "cms.goc_nothing": {"tr": "Paketlenecek içerik bulunamadı.",
                        "en": "No content found to package."},
    "cms.goc_report": {"tr": "Rapor: %s", "en": "Report: %s"},
    # --- içerik ve yetki seçenekleri (her bayrak ayrı) ---
    "opt.title": {"tr": "İçerik ve yetkiler", "en": "Content and rights"},
    "opt.hint": {
        "tr": "Her biri ayrı seçilir. Kapattığınız şey pakete hiç girmez; "
              "açık bıraktıklarınız etkilenmez.",
        "en": "Each is chosen separately. What you turn off never enters the "
              "package; what you leave on is unaffected."},
    "opt.deps": {"tr": "Bağımlılıklar (universe, bağlantı, zamanlanmış örnekler)",
                 "en": "Dependencies (universe, connection, scheduled instances)"},
    "opt.deps_hint": {
        "tr": "Ölçüldü: zamanlanmış rapor örnekleri de buradan geliyor. "
              "Kapatırsanız universe ve bağlantılar da pakete girmez.",
        "en": "Measured: scheduled report instances come from here too. "
              "Turning it off also drops universes and connections."},
    "opt.security": {"tr": "Nesne düzeyi yetkiler",
                     "en": "Object-level rights"},
    "opt.security_hint": {
        "tr": "Klasör ve rapor üzerindeki tekil yetkiler, reddedilenler dâhil.",
        "en": "Per-object rights on folders and reports, denials included."},
    "opt.app_security": {"tr": "Uygulama yetkileri (CMC, BI launch pad)",
                         "en": "Application rights (CMC, BI launch pad)"},
    "opt.app_security_hint": {
        "tr": "Kimin hangi uygulamayı açabildiği. Klasör yetkilerinden ayrıdır.",
        "en": "Who may open which application. Separate from folder rights."},
    "opt.top_security": {"tr": "Üst düzey (kök) yetkiler",
                         "en": "Top-level (root) rights"},
    "opt.top_security_hint": {
        "tr": "Kökten miras alınan yetkiler. Kapalıyken hedefteki kök "
              "yetkilerine dokunulmaz.",
        "en": "Rights inherited from the root. When off, the target's root "
              "rights are left alone."},
    "opt.comments": {"tr": "Rapor yorumları", "en": "Report comments"},
    "opt.federation": {"tr": "Data federation iş ilişkileri",
                       "en": "Data federation job relationships"},
    "opt.group_bi": {"tr": "Grup BI tercihlerinin üzerine yaz",
                     "en": "Overwrite group BI preferences"},
    "opt.group_bi_hint": {
        "tr": "Kapalıyken hedefteki grupların görünüm tercihleri korunur.",
        "en": "When off, the target groups' viewing preferences are kept."},
    "opt.users": {"tr": "Kullanıcılar:", "en": "Users:"},
    "opt.groups": {"tr": "Kullanıcı grupları:", "en": "User groups:"},
    "opt.mode_all": {"tr": "Hepsi", "en": "All"},
    "opt.mode_none": {"tr": "Hiçbiri", "en": "None"},
    "opt.mode_excludetp": {"tr": "AD/LDAP hariç", "en": "Excluding AD/LDAP"},
    "opt.mode_onlytp": {"tr": "Yalnız AD/LDAP", "en": "Only AD/LDAP"},
    "opt.principal_hint": {
        "tr": "Yetkilerde adı geçen kimlikler. Hedefte AD/LDAP kimliği henüz "
              "kurulmadıysa «AD/LDAP hariç» seçin: o kimlikler taşınamadığı "
              "için iş «kısmen başarılı» biter.",
        "en": "Identities named in the rights. If AD/LDAP authentication is "
              "not set up on the target yet, pick “Excluding AD/LDAP”: those "
              "identities cannot be promoted and the job ends “partial”."},
    "opt.import_hint": {
        "tr": "Bağımlılık, kullanıcı ve grup seçimi paket ÜRETİLİRKEN yapılır; "
              "geri yüklemede paketin içinde ne varsa odur.",
        "en": "Dependency, user and group selection happens when the package "
              "is BUILT; on restore the package contains what it contains."},
    "cms.folders_only_nosec": {
        "tr": "UYARI: «Nesne düzeyi yetkiler» KAPALI. Klasörler gidecek ama "
              "ÜZERLERİNDEKİ YETKİLER GİTMEYECEK. Yetkileri de istiyorsanız "
              "«İçerik ve yetkiler» altında o kutuyu açın.",
        "en": "WARNING: object-level rights are OFF. Folders will go but "
              "their rights will NOT. Turn that box on if you want rights."},
    "cms.folders_only": {
        "tr": "Yalnız klasörler ve yetkiler (içerik yok)",
        "en": "Folders and rights only (no content)"},
    "cms.folders_only_hint": {
        "tr": "Hiçbir rapor, universe veya bağlantı gönderilmez — yalnız "
              "klasörler, üzerlerindeki yetkiler ve o yetkide adı geçen "
              "kullanıcı/gruplar. İşler SEVİYE SEVİYE gider: önce en üst "
              "klasörler, o iş bitince bir alt seviye («Paket başına en çok "
              "nesne» 1 yapılırsa klasör başına tek iş). İçeriği sonra ayrı "
              "bir koşuda gönderin.",
        "en": "No report, universe or connection is sent — only folders, "
              "their rights, and the users/groups named in those rights. "
              "Send content in a second run afterwards."},
    "cms.delta": {
        "tr": "Yalnız şu tarihten sonra değişenleri taşı:",
        "en": "Move only what changed since:"},
    "cms.delta_hint": {
        "tr": "Tam göçten sonra, canlıya geçişe kadar kaynakta değişenleri "
              "hedefe yetiştirmek için. Kaynakta bu tarihten sonra oluşturulan "
              "ya da değişen raporlar, zamanlamalar, klasörler (içerik, ad, "
              "yer, yetki) ve universe'ler bulunur; taşınmadan önce adlarıyla "
              "görürsünüz. Değişen BAĞLANTILAR taşınmaz, yalnız bildirilir. "
              "Hedefte bağlantıları değiştirdiyseniz aşağıdaki «Bağımlılıklar» "
              "kutusunu kapatın; yoksa taşınan her raporla birlikte bağlantısı "
              "da üzerine yazılır. Kaynakta SİLİNEN nesne hedeften silinmez. "
              "Kayıtlar, kayıt klasörünün altında ayrı bir «fark-…» klasörüne "
              "yazılır; koşu eksiksiz biterse bir sonraki koşunun tarihi "
              "kendiliğinden önerilir.",
        "en": "For keeping the target current after the full migration, until "
              "go-live. Finds reports, schedules, folders (content, name, "
              "location, rights) and universes created or changed on the "
              "source since this date; they are listed by name before "
              "anything moves. Changed CONNECTIONS are reported, not moved. "
              "If you changed connections on the target, clear «Dependencies» "
              "below; otherwise each moved report overwrites its connection "
              "too. Objects DELETED on the source are not deleted on the "
              "target. Records go to a separate «fark-…» folder under the "
              "record folder; after a complete run the next date is suggested "
              "automatically."},
    "cms.delta_none": {
        "tr": "Bu tarihten sonra değişen nesne yok; taşınacak bir şey kalmadı.",
        "en": "Nothing changed since this date; there is nothing to move."},
    "cms.delta_out_of_scope": {
        "tr": "Değişen nesneler var ama hiçbiri seçtiğiniz kapsamda değil; "
              "taşınacak bir şey yok.",
        "en": "Objects changed, but none of them is in the selected scope; "
              "there is nothing to move."},
    "cms.delta_suggested_first": {
        "tr": "İlk fark koşusu: tarih bu kayıt klasöründeki en eski iş "
              "kaydından önerildi: %s (o kayıttan bir saat geri). Tam göç "
              "bundan önce başladıysa tarihi geri alın.",
        "en": "First delta run: date suggested from the oldest job record in "
              "this record folder: %s (one hour before it). If the full "
              "migration started earlier, move the date back."},
    "cms.delta_first_confirm": {
        "tr": "Bu, ilk «yalnız değişenler» koşusu (bu kayıt klasöründe önceki "
              "bir koşunun kaydı yok).\n\nKaynakta şu tarihten sonra "
              "değişenler aranacak:\n\n    %s\n\nBu tarih, tam göçün "
              "BAŞLADIĞI an ya da öncesi mi? Daha geç bir tarih yazılırsa "
              "aradaki değişiklikler taşınmaz ve sonraki koşularda da "
              "aranmaz.",
        "en": "This is the first «changed only» run (no earlier run is "
              "recorded in this record folder).\n\nThe source will be "
              "searched for changes since:\n\n    %s\n\nIs this the moment "
              "the full migration STARTED, or earlier? With a later date, "
              "changes in between are not moved and later runs will not "
              "look for them either."},
    "cms.delta_suggested": {
        "tr": "Tarih önceki başarılı koşudan önerildi: %s (o koşunun "
              "başlangıcından bir saat geri).",
        "en": "Date suggested from the last successful run: %s (one hour "
              "before that run started)."},
    "cms.family_only": {
        "tr": "İskelete yalnız seçtiğim klasör ailesini koy",
        "en": "Put only my selected folder family in the skeleton"},
    "cms.family_only_hint": {
        "tr": "Açıkken iskelet = seçtikleriniz + altları + hedefte yerlerini "
              "bulmaları için gereken ataları. Kapalıyken CMS'in TÜM klasör "
              "ağacı gider — seçmediğiniz kişisel ve sistem klasörleri dâhil.",
        "en": "When on, the skeleton is your selection plus its subfolders "
              "and the ancestors they need on the target. When off, the "
              "WHOLE CMS folder tree goes, personal folders included."},
    "cms.read_logs": {"tr": "Kayıtları çöz", "en": "Read job logs"},
    "cms.read_logs_hint": {
        "tr": "Biten bir göçün kaydını yeniden okur: hangi nesne hedefe "
              "gitmedi, SAP ne sebep yazdı? Göçü tekrar çalıştırmaz.",
        "en": "Re-reads the logs of a finished migration: which objects did "
              "not reach the target, and SAP's own reason. Runs nothing."},
    "cms.read_logs_start": {"tr": "Kayıtlar okunuyor: %s",
                            "en": "Reading job logs: %s"},
    "cms.read_logs_none": {
        "tr": "Bu klasörde okunacak lcm_cli kaydı yok "
              "(_loglar_dogrudan / _loglar_geri / _loglar).",
        "en": "No lcm_cli logs to read in this folder "
              "(_loglar_dogrudan / _loglar_geri / _loglar)."},
    "cms.read_logs_done": {
        "tr": "%d nesne okundu, %d tanesi hedefe gitmemiş.",
        "en": "%d objects read, %d did not reach the target."},
    "cms.threads": {"tr": "Eşzamanlı oturum:", "en": "Parallel sessions:"},
    "cms.batch": {"tr": "Duraklama aralığı:", "en": "Pause every:"},
    "cms.pause": {"tr": "Duraklama (ms):", "en": "Pause (ms):"},
    "cms.incremental": {"tr": "Artımlı (değişmeyeni atla)",
                        "en": "Incremental (skip unchanged)"},
    "cms.threads_hint": {
        "tr": "Her eşzamanlı oturum CMS'te ayrı bir oturum açar ve FRS yükünü o "
              "kat artırır. 1 = seri (en güvenli). Önce 2–3 ile deneyin; CMS "
              "yoğunsa ya da oturum sınırınız darsa 1'de bırakın.",
        "en": "Each parallel session opens its own CMS session and multiplies "
              "FRS load. 1 = serial (safest). Try 2–3 first."},
    "cms.method_direct_start": {
        "tr": "Doğrudan indirme — %d eşzamanlı oturum, her %d raporda %d ms duraklama.",
        "en": "Direct download — %d parallel sessions, %d ms pause every %d reports."},
    "cms.download": {"tr": "İndir", "en": "Download"},
    # Doğrudan göçte hiçbir şey İNMEZ; düğme "İndir" derse kullanıcı bu
    # yöntemin var olduğunu düğmeye bakarak anlayamaz.
    "cms.move": {"tr": "Taşı", "en": "Move"},
    "cms.downloading": {"tr": "İndiriliyor…", "en": "Downloading…"},
    "cms.analyze_downloaded": {"tr": "İndirilenleri aç",
                               "en": "Open what was downloaded"},
    "cms.clear_log": {"tr": "Logu Temizle", "en": "Clear Log"},
    "cms.need_host_user": {"tr": "CMS sunucu ve kullanıcı zorunludur.",
                           "en": "CMS server and user are required."},
    "cms.need_target": {"tr": "Hedef klasör zorunludur.",
                        "en": "Target folder is required."},
    "cms.fetching": {"tr": "--- Klasörler getiriliyor…",
                     "en": "--- Fetching folders…"},
    "cms.folders_listed": {"tr": "klasör listelendi. Kutucuklara tıklayarak seçin "
                                 "(seçmezseniz tümü tek dosyada).",
                           "en": "folders listed. Click the checkboxes to select "
                                 "(if none, all in one file)."},
    "cms.testing_conn": {"tr": "--- Bağlantı testi:", "en": "--- Connection test:"},
    "cms.export_start": {"tr": "--- LCMBIAR export başlıyor:",
                         "en": "--- LCMBIAR export starting:"},
    "cms.scope_folders": {"tr": "klasör (her biri ayrı .lcmbiar)",
                          "en": "folders (separate .lcmbiar each)"},
    "cms.scope_all": {"tr": "TÜM WebI (tek .lcmbiar)",
                      "en": "ALL WebI (single .lcmbiar)"},
    "cms.errors_above": {"tr": "hatanın örnekleri yukarıda",
                         "en": "error samples above"},

    # ------------------------------------------------------- ayarlar penceresi
    "set.title": {"tr": "Ayarlar — Dosya Yolları",
                  "en": "Settings — File Paths"},
    "set.header": {"tr": "SAP / Java Dosya Yolları", "en": "SAP / Java File Paths"},
    "set.hint": {
        "tr": "Boş bırakılan alanlarda otomatik arama kullanılır. Öncelik: "
              "buradaki ayar → ortam değişkeni → otomatik arama.",
        "en": "Empty fields fall back to automatic detection. Priority: this "
              "setting → environment variable → automatic search."},
    "set.saved_to": {"tr": "Ayarlar şuraya kaydedilir:",
                     "en": "Settings are saved to:"},
    "set.autodetect": {"tr": "Otomatik Bul", "en": "Auto Detect"},
    "set.clear_all": {"tr": "Tümünü Temizle", "en": "Clear All"},
    "set.refresh": {"tr": "Durumu Yenile", "en": "Refresh Status"},
    "set.empty": {"tr": "(boş — otomatik arama kullanılır)",
                  "en": "(empty — automatic detection used)"},
    "set.found": {"tr": "✓ bulundu", "en": "✓ found"},
    "set.not_found": {"tr": "✗ bu yol mevcut değil", "en": "✗ this path does not exist"},
    "set.not_detected": {"tr": "Otomatik bulunamadı — lütfen 'Gözat' ile seçin.",
                         "en": "Not detected automatically — please use 'Browse'."},
    "set.missing_confirm": {"tr": "Şu yollar mevcut değil:",
                            "en": "These paths do not exist:"},
    "set.save_anyway": {"tr": "Yine de kaydedilsin mi?", "en": "Save anyway?"},
    "set.saved": {"tr": "Kaydedildi:", "en": "Saved:"},
    "set.save_failed": {"tr": "Kaydedilemedi:", "en": "Could not save:"},
    "set.pick_dir": {"tr": "Klasör seçin", "en": "Select folder"},
    "set.pick_file": {"tr": "Dosya seçin", "en": "Select file"},
    "set.lang_changed": {
        "tr": "Dil değiştirildi. Arayüz yeniden yükleniyor…",
        "en": "Language changed. Reloading interface…"},

    # -------------------------------------------------- ayarlar: yol açıklamaları
    "path.lcm_cli.label": {"tr": "lcm_cli.bat", "en": "lcm_cli.bat"},
    "path.lcm_cli.desc": {
        "tr": r"Promotion Management CLI. Genelde <BOE>\win64_x64\scripts\lcm_cli.bat",
        "en": r"Promotion Management CLI. Usually <BOE>\win64_x64\scripts\lcm_cli.bat"},
    "path.java_exe.label": {"tr": "java.exe", "en": "java.exe"},
    "path.java_exe.desc": {
        "tr": r"BOE gömülü SAP JVM: <BOE>\win64_x64\sapjvm\bin\java.exe (Java 8)",
        "en": r"BOE bundled SAP JVM: <BOE>\win64_x64\sapjvm\bin\java.exe (Java 8)"},
    "path.boe_java_lib.label": {"tr": "BOE Java SDK klasörü",
                                "en": "BOE Java SDK folder"},
    "path.boe_java_lib.desc": {
        "tr": r"cesession.jar'ın bulunduğu klasör: <BOE>\java\lib",
        "en": r"Folder containing cesession.jar: <BOE>\java\lib"},
    "path.boe_home.label": {"tr": "BOE kurulum kökü", "en": "BOE installation root"},
    "path.boe_home.desc": {
        "tr": r"Örn. C:\Program Files (x86)\SAP BusinessObjects\...Enterprise XI 4.0",
        "en": r"E.g. C:\Program Files (x86)\SAP BusinessObjects\...Enterprise XI 4.0"},
    "path.sl_sdk_lib.label": {"tr": "Semantic Layer SDK klasörü",
                              "en": "Semantic Layer SDK folder"},
    "path.sl_sdk_lib.desc": {
        "tr": "com.sap.sl.sdk.authoring.jar'ın bulunduğu klasör "
              "(universe tablo/kolon okumak için)",
        "en": "Folder containing com.sap.sl.sdk.authoring.jar "
              "(to read universe tables/columns)"},
    "path.export_dir.label": {"tr": "Varsayılan indirme klasörü",
                              "en": "Default download folder"},
    "path.export_dir.desc": {
        "tr": "CMS'ten indirilen LCMBIAR dosyalarının varsayılan hedefi",
        "en": "Default target for LCMBIAR files downloaded from CMS"},

    # ---------------------------------------------------- lcmbiar düzenleyici
    "ed.title": {"tr": "LCMBIAR Düzenle", "en": "Edit LCMBIAR"},
    "ed.pick": {"tr": "LCMBIAR / WID dosyası seçin", "en": "Select LCMBIAR / WID file"},
    "ed.not_zip": {"tr": "Bu dosya bir ZIP arşivi değil.",
                   "en": "This file is not a ZIP archive."},
    "ed.reading": {"tr": "Okunuyor…", "en": "Reading…"},
    "ed.col_kind": {"tr": "Tür", "en": "Kind"},
    "ed.col_size": {"tr": "Boyut", "en": "Size"},
    "ed.col_entry": {"tr": "Arşiv içi yol", "en": "Path in archive"},
    "ed.extract": {"tr": "Seçileni Dışa Aktar…", "en": "Extract Selected…"},
    "ed.remove": {"tr": "Seçileni Arşivden Çıkar…", "en": "Remove Selected…"},
    "ed.kind_webi": {"tr": "WebI (.wid)", "en": "WebI (.wid)"},
    "ed.kind_inner": {"tr": "iç arşiv", "en": "inner archive"},
    "ed.kind_xml": {"tr": "XML/indeks", "en": "XML/index"},
    "ed.kind_props": {"tr": "properties", "en": "properties"},
    "ed.kind_other": {"tr": "diğer", "en": "other"},
    "ed.items": {"tr": "öğe", "en": "items"},
    "ed.webi_reports": {"tr": "WebI raporu", "en": "WebI reports"},
    "ed.inner_hint": {"tr": "(iç arşiv varsa raporlar onun içindedir)",
                      "en": "(if there is an inner archive, reports are inside it)"},
    "ed.select_first": {"tr": "Önce bir öğe seçin.", "en": "Select an item first."},
    "ed.pick_outdir": {"tr": "Dışa aktarılacak klasör", "en": "Folder to extract into"},
    "ed.extracted": {"tr": "öğe dışa aktarıldı:", "en": "items extracted:"},
    "ed.extract_failed": {"tr": "Dışa aktarılamadı:", "en": "Could not extract:"},
    "ed.select_remove": {"tr": "Önce çıkarılacak öğeleri seçin.",
                         "en": "Select the items to remove first."},
    "ed.remove_confirm": {
        "tr": "öğe arşivden çıkarılacak.\n\nOrijinal dosya '.bak' olarak "
              "yedeklenip yeni arşiv yazılacak. Devam?",
        "en": "items will be removed from the archive.\n\nThe original will be "
              "backed up as '.bak' and a new archive written. Continue?"},
    "ed.removed": {"tr": "öğe çıkarıldı.\nYedek:", "en": "items removed.\nBackup:"},
    "ed.remove_failed": {"tr": "Çıkarılamadı:", "en": "Could not remove:"},
    "ed.read_failed": {"tr": "Okunamadı:", "en": "Could not read:"},
    # --- Etki Analizi sayfası (lineage / impact) ---
    "menu.view.impact": {"tr": "Etki Analizi", "en": "Impact Analysis"},
    "tab.impact": {"tr": "  Etki Analizi  ", "en": "  Impact Analysis  "},
    "imp.tab_impact": {"tr": "  Etki  ", "en": "  Impact  "},
    "imp.tab_health": {"tr": "  Sağlık Denetimi  ", "en": "  Health Check  "},
    "imp.what": {"tr": "Ne değişecek?", "en": "What is changing?"},
    "imp.kind_column": {"tr": "Kolon", "en": "Column"},
    "imp.kind_table": {"tr": "Tablo", "en": "Table"},
    "imp.kind_object": {"tr": "Universe nesnesi", "en": "Universe object"},
    "imp.search": {"tr": "Ara:", "en": "Search:"},
    "imp.run": {"tr": "Etkiyi Göster", "en": "Show Impact"},
    "imp.export": {"tr": "Dışa Aktar", "en": "Export"},
    "imp.refresh": {"tr": "Denetimi Çalıştır", "en": "Run Check"},
    "imp.col_what": {"tr": "Etkilenen", "en": "Affected"},
    "imp.col_detail": {"tr": "Ayrıntı", "en": "Detail"},
    "imp.col_finding": {"tr": "Bulgu", "en": "Finding"},
    "imp.query": {"tr": "sorgu", "en": "query"},
    "imp.hint": {
        "tr": "Soldan bir hedef seçip “Etkiyi Göster”e basın. "
              "Kolon ve tablo listeleri, universe içeriği okunmuş universe'lerden gelir.",
        "en": "Pick a target on the left and press “Show Impact”. "
              "Column and table lists come from universes whose content has been read."},
    "imp.building": {"tr": "Lineage indeksi kuruluyor…", "en": "Building lineage index…"},
    "imp.targets": {"tr": "%d %s listelendi", "en": "%d %s listed"},
    "imp.none": {"tr": "Bu hedefe dayanan universe nesnesi yok.",
                 "en": "No universe object depends on this target."},
    "imp.no_report": {"tr": "(hiçbir raporda kullanılmıyor — ölü nesne adayı)",
                      "en": "(not used in any report — dead object candidate)"},
    "imp.partial": {
        "tr": "⚠ %d nesnenin SQL'i çözülemedi — bu liste eksik olabilir "
              "(Sağlık Denetimi sekmesine bakın).",
        "en": "⚠ SQL of %d objects could not be parsed — this list may be incomplete "
              "(see Health Check tab)."},
    "imp.match_rate": {
        "tr": "Eşleşme: %d kesin · %d olası · %d eşleşmedi  (%.0f%%)",
        "en": "Matching: %d exact · %d probable · %d unmatched  (%.0f%%)"},
    "imp.more": {"tr": "… %d satır daha", "en": "… %d more rows"},
    "imp.h_unmatched": {"tr": "Eşleşmeyen rapor nesneleri",
                        "en": "Unmatched report objects"},
    "imp.h_unmatched_hint": {
        "tr": "Universe'te karşılığı bulunamadı — silinmiş ya da yeniden adlandırılmış olabilir",
        "en": "No counterpart in the universe — may be deleted or renamed"},
    "imp.h_uncertain": {"tr": "Kesin olmayan eşleşmeler", "en": "Uncertain matches"},
    "imp.h_uncertain_hint": {
        "tr": "Tahmine dayanır; etki listesinde 'olası' olarak geçer",
        "en": "Based on a guess; shown as 'probable' in impact lists"},
    "imp.h_dead": {"tr": "Hiç kullanılmayan universe nesneleri",
                   "en": "Unused universe objects"},
    "imp.h_dead_hint": {
        "tr": "Bu analizdeki hiçbir rapor kullanmıyor — kapsam dışı raporlar olabilir",
        "en": "No report in this analysis uses them — other reports may exist"},
    "imp.h_orphan": {"tr": "Şemada karşılığı olmayan kolonlar",
                     "en": "Columns missing from the schema"},
    "imp.h_orphan_hint": {
        "tr": "Nesnenin SQL'i data foundation'da bulunmayan bir kolona dayanıyor",
        "en": "Object SQL references a column absent from the data foundation"},
    "imp.h_unparsed": {"tr": "SQL'i çözülemeyen nesneler",
                       "en": "Objects whose SQL could not be parsed"},
    "imp.h_unparsed_hint": {
        "tr": "Bu nesneler kolon düzeyi etki analizinde eksik kalır",
        "en": "These objects are missing from column-level impact analysis"},
    "imp.nothing_export": {"tr": "Önce bir etki analizi çalıştırın.",
                           "en": "Run an impact analysis first."},
    "imp.exported": {"tr": "Kaydedildi:\n%s", "en": "Saved:\n%s"},
    "imp.export_fail": {"tr": "Dışa aktarılamadı:", "en": "Export failed:"},
    # --- rapor içi katman (değişkenler / fiilen kullanım) ---
    "imp.variable": {"tr": "değişken", "en": "variable"},
    "imp.not_used": {"tr": "⚠ sorguda çekiliyor ama raporda kullanılmıyor",
                     "en": "⚠ fetched by the query but not used in the report"},
    "imp.var_unresolved": {
        "tr": "(adı WDMGraph'ta bulunmayan küp kolonu: %s — büyük olasılıkla "
              "başka bir rapor değişkeni)",
        "en": "(cube column with no name in WDMGraph: %s — most likely another "
              "report variable)"},
    "imp.h_fetched_unused": {"tr": "Sorguda çekilip raporda kullanılmayan nesneler",
                             "en": "Objects fetched but unused in the report"},
    "imp.h_fetched_unused_hint": {
        "tr": "Sorguyu boş yere ağırlaştırır; kaldırılabilir aday",
        "en": "Needlessly heavies the query; candidate for removal"},
    "imp.h_variables": {"tr": "Rapor değişkenleri", "en": "Report variables"},
    "imp.h_variables_hint": {
        "tr": "Formülün dayandığı nesneler — dolaylı bağımlılık",
        "en": "Objects the formula depends on — indirect dependency"},
    # --- universe kalite denetimi (lint) ---
    "imp.h_lint_high": {"tr": "Kalite denetimi — yüksek önem",
                        "en": "Quality check — high severity"},
    "imp.h_lint_med": {"tr": "Kalite denetimi — orta önem",
                       "en": "Quality check — medium severity"},
    "imp.h_lint_low": {"tr": "Kalite denetimi — düşük önem",
                       "en": "Quality check — low severity"},
    "imp.h_lint_hint": {
        "tr": "IDT'nin Check Integrity denetiminin CMS'e dokunmadan yapılabilen kısmı",
        "en": "The part of IDT's Check Integrity that works without touching the CMS"},
    "imp.lint_skipped": {"tr": "%d universe içeriği okunmadığı için denetlenmedi",
                         "en": "%d universes skipped (content not read)"},
    # --- iki analiz arası fark (diff) ---
    "imp.tab_diff": {"tr": "  Karşılaştırma  ", "en": "  Comparison  "},
    "imp.diff_hint": {
        "tr": "Şu anki analizi daha önce kaydedilmiş bir .wiproj / .wiuni dosyasıyla "
              "karşılaştırır. Var olan raporları etkileyen değişiklikler ayrı ve başta "
              "listelenir — “bu değişikliği yaparsam ne kırılır?” sorusunun cevabı.",
        "en": "Compares the current analysis with a previously saved .wiproj / .wiuni "
              "file. Changes that affect existing reports are listed separately and "
              "first — the answer to “what breaks if I make this change?”"},
    "imp.diff_pick": {"tr": "Karşılaştırılacak dosyayı seç…",
                      "en": "Pick a file to compare…"},
    "imp.diff_running": {"tr": "Karşılaştırılıyor…", "en": "Comparing…"},
    "imp.diff_no_current": {"tr": "Önce bir analiz yapın ya da proje açın.",
                            "en": "Run an analysis or open a project first."},
    "imp.diff_fail": {"tr": "Dosya okunamadı:", "en": "Could not read the file:"},
    "imp.diff_same": {"tr": "Fark bulunamadı.", "en": "No differences found."},
    "imp.diff_risky": {"tr": "⚠ Var olan raporları etkileyen değişiklikler",
                       "en": "⚠ Changes affecting existing reports"},
    "imp.diff_risky_hint": {"tr": "Bu değişiklikler yapılırsa aşağıdaki raporlar etkilenir",
                            "en": "If applied, the reports below are affected"},
    "imp.diff_other": {"tr": "Diğer değişiklikler", "en": "Other changes"},
    "imp.col_change": {"tr": "Değişiklik", "en": "Change"},
    "imp.col_affected": {"tr": "Etkilenen raporlar", "en": "Affected reports"},
    "imp.full_report": {"tr": "Tam Raporu Dışa Aktar (Excel)",
                        "en": "Export Full Report (Excel)"},
    # --- genel arama ---
    "imp.tab_search": {"tr": "  Arama  ", "en": "  Search  "},
    "imp.search_hint": {
        "tr": "Envanterin tamamında arar: rapor ve klasör adları, sorgular, rapor "
              "nesneleri, rapor değişkenleri, universe'ler ve nesneleri, SELECT/WHERE "
              "metni, tablolar ve kolonlar. Türkçe büyük/küçük harfe duyarlı değildir.",
        "en": "Searches the whole inventory: report and folder names, queries, report "
              "objects, report variables, universes and their objects, SELECT/WHERE "
              "text, tables and columns."},
    "imp.search_go": {"tr": "Ara", "en": "Search"},
    "imp.col_hit": {"tr": "Bulunan", "en": "Match"},
    "imp.col_where": {"tr": "Nerede", "en": "Where"},
    "home.impact.title": {"tr": "Etki Analizi", "en": "Impact Analysis"},
    "home.impact.desc": {
        "tr": "Bir kolon ya da nesne değişirse hangi raporların etkileneceğini görün; "
              "sağlık denetimi ve karşılaştırma da burada.",
        "en": "See which reports break if a column or object changes; health check "
              "and comparison live here too."},
    # --- kapsam uyarıları (boş liste yanıltmasın) ---
    "imp.no_universe": {
        "tr": "⚠ Bu analizde universe tanımı yok — kolon/tablo düzeyi etki analizi "
              "yapılamaz. Universe içeren bir arşiv açın ya da Universe'ler sayfasından "
              "“🔓 İçeriği Oku (CMS)” ile okuyun.",
        "en": "⚠ No universe definitions in this analysis — column/table level impact "
              "is not possible. Open an archive containing universes, or read their "
              "content from the Universes page."},
    "imp.no_content": {
        "tr": "⚠ %d universe bulundu ama HİÇBİRİNİN İÇERİĞİ OKUNMAMIŞ. Kolon ve tablo "
              "listeleri boş; bu “etki yok” demek DEĞİLDİR. Universe'ler sayfasından "
              "“🔓 İçeriği Oku (CMS)” ile okuyun.",
        "en": "⚠ %d universes found but NONE of their content has been read. Column and "
              "table lists are empty; this does NOT mean “no impact”. Read their content "
              "from the Universes page."},
    "imp.partial_coverage": {
        "tr": "⚠ %d/%d universe'ün içeriği okunmuş — okunmayanlara dayanan etkiler bu "
              "listede GÖRÜNMEZ.",
        "en": "⚠ Content read for %d/%d universes — impacts via the others are NOT shown."},
    # --- "neden bu eşleşti?" kanıt zinciri ---
    "imp.why_title": {"tr": "Neden bu eşleşti? — %s",
                      "en": "Why did this match? — %s"},
    "imp.why_hint": {
        "tr": "Bu eşleşmenin kanıt zinciri: identifier mi tuttu yoksa ad mı, "
              "SELECT nasıl çözüldü, hangi kolonlar çıktı, başka aday var mıydı. "
              "Etki analizine güvenmek için sonucun doğru olması yetmez; neden öyle "
              "olduğunun gösterilebilmesi gerekir.",
        "en": "The evidence chain for this match: did the identifier match or only "
              "the name, how was the SELECT resolved, which columns came out, were "
              "there other candidates."},
    # --- anlık görüntü deposu (menü) ---
    "menu.file.store": {"tr": "Depoya Kaydet (paylaşımlı)…",
                        "en": "Save to Store (shared)…"},
    "store.label_prompt": {
        "tr": "Bu anlık görüntüye bir etiket verin (ör. PROD-2026-08).\n"
              "Boş bırakabilirsiniz.",
        "en": "Give this snapshot a label (e.g. PROD-2026-08).\nMay be left empty."},
    "store.saving": {"tr": "Depoya yazılıyor…", "en": "Writing to store…"},
    "store.saved": {"tr": "Anlık görüntü #%d yazıldı:\n%s\n\n"
                          "Geçmişi görmek için:  cli gecmis --depo <dosya> --trend",
                    "en": "Snapshot #%d written:\n%s"},
    "store.failed": {"tr": "Depoya yazılamadı:", "en": "Could not write to store:"},
    # --- PowerDesigner modeli ---
    "imp.tab_model": {"tr": "  Model  ", "en": "  Model  "},
    "imp.model_hint": {
        "tr": "PowerDesigner fiziksel modelini (.pdm) yükleyin. Model, veri tabanının "
              "sözleşmesidir: gerçek kolon listesini ve doğru kardinaliteyi o bilir. "
              "Yüklendiğinde “modeldeki bu kolonu değiştirirsem hangi rapor kırılır?” "
              "sorusu cevaplanabilir — bir kolona çift tıklayın.",
        "en": "Load a PowerDesigner physical model (.pdm). The model is the database "
              "contract: it knows the real column list and the correct cardinality. "
              "Double-click a column to see which reports depend on it."},
    "imp.model_pick": {"tr": "Model Klasörünü Seç…", "en": "Pick Model Folder…"},
    "imp.model_loading": {"tr": "Model okunuyor…", "en": "Reading model…"},
    "imp.model_fail": {"tr": "Model okunamadı:", "en": "Could not read the model:"},
    "imp.model_empty": {"tr": "Seçilen klasörde okunabilir .pdm dosyası bulunamadı.",
                        "en": "No readable .pdm file found in the selected folder."},
    "imp.model_columns": {"tr": "Model kolonları  (● BI kullanıyor · ○ kullanmıyor)",
                          "en": "Model columns  (● used by BI · ○ unused)"},
    "imp.model_findings": {"tr": "Model ile universe arasındaki tutarsızlıklar",
                           "en": "Inconsistencies between model and universe"},
    "imp.model_unused": {
        "tr": "%s — bu kolonu hiçbir universe kullanmıyor.\n\nModelde var ama BI "
              "tarafında karşılığı yok; kaldırılması bu analizdeki hiçbir raporu "
              "etkilemez.",
        "en": "%s — no universe uses this column."},
    "imp.model_diff": {"tr": "Önceki Sürümle Karşılaştır…",
                       "en": "Compare With Previous Version…"},
    "imp.model_diff_pick": {
        "tr": "Karşılaştırılacak ESKİ model klasörünü seçin",
        "en": "Pick the OLD model folder to compare against"},
    "imp.model_need_first": {
        "tr": "Önce “Model Klasörünü Seç” ile bir model yükleyin.",
        "en": "Load a model first with “Pick Model Folder”."},
    "imp.model_diff_unmeasured": {
        "tr": "Universe içeriği okunmadığı için etki ÖLÇÜLEMEDİ — bu liste "
              "“hiçbir rapor etkilenmiyor” demek değildir",
        "en": "Impact COULD NOT BE MEASURED (universe content not read) — this "
              "does not mean no report is affected"},

    # ================================================= yeni arayüz (Qt) =====
    # 17.12.2026 — arayüz baştan tasarlandı. Aşağıdaki anahtarlar yalnız yeni
    # kabukta geçiyor; eski Tk arayüzü bunlara dokunmuyor.
    "nav.collapse": {"tr": "Gezinmeyi daralt", "en": "Collapse navigation"},
    "nav.expand": {"tr": "Gezinmeyi genişlet", "en": "Expand navigation"},
    "nav.view": {"tr": "Görünüm", "en": "View"},

    "palette.hint": {"tr": "Sayfa ya da komut arayın…",
                     "en": "Search pages and commands…"},
    "palette.page": {"tr": "sayfa", "en": "page"},
    "palette.command": {"tr": "komut", "en": "command"},
    "palette.open": {"tr": "Komut kutusu", "en": "Command box"},

    "view.dense": {"tr": "Sık", "en": "Dense"},
    "view.cozy": {"tr": "Orta", "en": "Cozy"},
    "view.roomy": {"tr": "Ferah", "en": "Roomy"},
    "view.zoom_in": {"tr": "Büyüt (Ctrl +)", "en": "Zoom in (Ctrl +)"},
    "view.zoom_out": {"tr": "Küçült (Ctrl −)", "en": "Zoom out (Ctrl −)"},
    "view.zoom_reset": {"tr": "Normal boy (Ctrl 0)",
                        "en": "Actual size (Ctrl 0)"},
    "view.theme": {"tr": "Açık / koyu tema", "en": "Light / dark theme"},
    "view.scale": {"tr": "Arayüz ölçeği", "en": "Interface scale"},
    "view.density": {"tr": "Satır yoğunluğu", "en": "Row density"},

    "log.find": {"tr": "Kayıtta ara", "en": "Search the log"},
    "log.follow": {"tr": "Sona git ve izle", "en": "Jump to end and follow"},
    "log.copy": {"tr": "Tümünü kopyala", "en": "Copy everything"},
    "log.clear": {"tr": "Temizle", "en": "Clear"},
    "log.lines": {"tr": "satır", "en": "lines"},

    "table.copy_cells": {"tr": "Seçili hücreleri kopyala",
                         "en": "Copy selected cells"},
    "table.copy_all": {"tr": "Görünen tabloyu kopyala",
                       "en": "Copy the visible table"},
    "table.fit_columns": {"tr": "Sütunları içeriğe göre ayarla",
                          "en": "Fit columns to content"},
    "table.rows": {"tr": "satır", "en": "rows"},
    "table.of": {"tr": "/", "en": "of"},
    "table.filtered": {"tr": "süzüldü", "en": "filtered"},

    "common.all": {"tr": "Tümü", "en": "All"},
    "common.none": {"tr": "Hiçbiri", "en": "None"},
    "common.search": {"tr": "Ara", "en": "Search"},
    "common.copy": {"tr": "Kopyala", "en": "Copy"},
    "common.refresh": {"tr": "Yenile", "en": "Refresh"},
    "common.open": {"tr": "Aç", "en": "Open"},
    "common.apply": {"tr": "Uygula", "en": "Apply"},
    "common.expand": {"tr": "Hepsini aç", "en": "Expand all"},
    "common.collapse": {"tr": "Hepsini kapat", "en": "Collapse all"},

    "empty.archive.title": {"tr": "Henüz bir arşiv açılmadı",
                            "en": "No archive opened yet"},
    "empty.archive.body": {
        "tr": "Bir .wid dosyası, .wid içeren bir klasör ya da bir "
              ".biar/.lcmbiar seçin. Raporlardaki universe nesneleri burada "
              "listelenir.",
        "en": "Pick a .wid file, a folder of .wid files, or a .biar/.lcmbiar "
              "archive. The universe objects in those reports appear here."},
    "empty.universe.title": {"tr": "Arşivde universe tanımı yok",
                             "en": "No universe definitions in this archive"},
    "empty.universe.body": {
        "tr": "Universe listesi .biar/.lcmbiar arşivlerinden ya da CMS'ten "
              "okunur. İçeriği görmek için “İçeriği oku” düğmesini kullanın.",
        "en": "Universe definitions come from .biar/.lcmbiar archives or from "
              "the CMS. Use “Read content” to fill in the details."},
    "empty.pick_universe.title": {"tr": "Soldan bir universe seçin",
                                  "en": "Pick a universe on the left"},
    "empty.pick_universe.body": {
        "tr": "Seçtiğiniz universe'ün nesneleri, tabloları ve ayarları burada "
              "görünür.",
        "en": "The objects, tables and settings of the universe you pick "
              "appear here."},
    "empty.schema.title": {"tr": "Şema çizilecek universe yok",
                           "en": "No universe to draw"},
    "empty.filtered.title": {"tr": "Süzgece uyan satır yok",
                             "en": "No rows match the filter"},
    "empty.filtered.body": {"tr": "Arama kutusunu boşaltın ya da süzgeçleri "
                                  "temizleyin.",
                            "en": "Clear the search box or reset the filters."},

    "home.recent": {"tr": "Son açılanlar", "en": "Recent"},
    "home.recent_empty": {"tr": "Henüz bir proje açılmadı.",
                          "en": "No project opened yet."},
    "home.start": {"tr": "Nereden başlamak istersiniz?",
                   "en": "Where would you like to start?"},
    "home.state": {"tr": "Durum", "en": "State"},
    "home.no_data": {"tr": "Yüklü veri yok", "en": "Nothing loaded"},

    "filter.column_filters": {"tr": "Sütun süzgeçleri", "en": "Column filters"},
    "filter.hint": {"tr": "Tüm sütunlarda ara", "en": "Search every column"},

    "cms.log_saved": {"tr": "İş kaydı kaydedildi:", "en": "Job log saved:"},
    "cms.method_title": {"tr": "Yöntem", "en": "Method"},
    "cms.target_title": {"tr": "Hedef sistem", "en": "Target system"},

    "app.classic": {"tr": "Klasik arayüz", "en": "Classic interface"},
    "app.classic_hint": {
        "tr": "Önceki Tkinter arayüzünü açar. Yeni arayüzde bir sorun olursa "
              "iş durmaz.",
        "en": "Opens the previous Tkinter interface, so work does not stop if "
              "the new one misbehaves."},
}


def register(mapping: dict[str, dict[str, str]]) -> None:
    """Bir modül kendi metinlerini sözlüğe ekler.

    Var olan bir anahtar EZİLMEZ — ortak tablo her zaman kazanır. Böylece
    sayfalar kendi metinlerini yanlarında taşıyabiliyor ve bu dosya tek bir
    dev liste olmaktan çıkıyor.
    """
    for key, value in mapping.items():
        TRANSLATIONS.setdefault(key, value)


def set_language(lang: str) -> None:
    global _current
    if lang in ("tr", "en"):
        _current = lang


def get_language() -> str:
    return _current


def t(key: str, *args) -> str:
    """Anahtarın çevirisini döndürür. args verilirse str.format uygulanır."""
    entry = TRANSLATIONS.get(key)
    if not entry:
        return key
    text = entry.get(_current) or entry.get("tr") or key
    if args:
        try:
            return text.format(*args)
        except Exception:
            return text
    return text


def load_saved_language() -> str:
    """Ayarlardan dili okuyup etkinleştirir."""
    try:
        from ..parser import settings as st
        lang = st.get("language", "tr")
    except Exception:
        lang = "tr"
    set_language(lang if lang in ("tr", "en") else "tr")
    return get_language()
