"""Qt arayüzüne özel metinler.

Ortak sözlüğü (``ui/i18n.py``) kalabalıklaştırmamak için buradalar.
``register()`` var olan bir anahtarı EZMEZ, yani Tk sürümünün metinleri
olduğu gibi kalır.
"""

from __future__ import annotations

from ..ui import i18n

i18n.register({
    # ------------------------------------------------------------ gezinme
    "nav.group_work": {"tr": "ÇALIŞMA", "en": "WORK"},
    "nav.group_cms": {"tr": "CMS", "en": "CMS"},
    "nav.home": {"tr": "Ana sayfa", "en": "Home"},
    "nav.universes": {"tr": "Universe'ler", "en": "Universes"},
    "nav.schema": {"tr": "Şema", "en": "Schema"},
    "nav.foundation": {"tr": "Veri temeli", "en": "Data foundation"},
    "nav.impact": {"tr": "Etki analizi", "en": "Impact"},
    "nav.notes": {"tr": "Notlar", "en": "Notes"},
    "nav.connection": {"tr": "Bağlantı", "en": "Connection"},
    # Sayfa artık yalnız "indirme" değil: dört yöntemden biri hiçbir şey
    # indirmeden doğrudan hedef CMS'e taşıyor.
    "nav.cms": {"tr": "Taşı / indir", "en": "Move / download"},
    "nav.restore": {"tr": "Geri yükle", "en": "Restore"},

    # ------------------------------------------------------------- purge
    "nav.purge": {"tr": "Purge",
        "en": "Purge"},
    "purge.title": {"tr": "Purge: rapor verisini boşalt",
        "en": "Purge: empty report data"},
    "purge.intro": {"tr": "Seçtiğiniz ana raporların içinde saklı veriyi siler. Raporun kendisi, sorguları ve zamanlanmış kopyaları kalır. Yenilenemeyen ya da başka rapora kaynak olan raporlara dokunulmaz.",
        "en": "Removes the data saved inside the selected main reports. The report, its queries and its scheduled instances stay. Reports that cannot be refreshed or that feed another report are left alone."},
    "purge.server": {"tr": "Sunucu",
        "en": "Server"},
    "purge.port": {"tr": "REST portu",
        "en": "REST port"},
    "purge.port_tip": {"tr": "Genelde 6405; REST servisi Tomcat üzerindeyse 8080. CMS'in 6400 portu değildir.",
        "en": "Usually 6405, or 8080 when REST runs on Tomcat. Not the CMS port 6400."},
    "purge.backup": {"tr": "Yedek",
        "en": "Backup"},
    "purge.backup_on": {"tr": "Önce .wid yedeği al",
        "en": "Save a .wid backup first"},
    "purge.find": {"tr": "Rapor ya da klasör ara",
        "en": "Find a report or folder"},
    "purge.personal": {"tr": "Kişisel klasör ve gelen kutularını da göster",
        "en": "Show personal folders and inboxes"},
    "purge.all": {"tr": "Tümünü seç",
        "en": "Select all"},
    "purge.none": {"tr": "Seçimi kaldır",
        "en": "Clear selection"},
    "purge.col_name": {"tr": "Rapor",
        "en": "Report"},
    "purge.col_date": {"tr": "Değişme tarihi",
        "en": "Changed"},
    "purge.col_result": {"tr": "Sonuç",
        "en": "Result"},
    "purge.list": {"tr": "Raporları listele",
        "en": "List reports"},
    "purge.dry": {"tr": "Dene (kaydetmez)",
        "en": "Try (does not save)"},
    "purge.dry_tip": {"tr": "Raporu sunucuda açar, boşaltmayı dener ve kaydetmeden kapatır.",
        "en": "Opens each report on the server, tries the purge and closes it without saving."},
    "purge.run": {"tr": "Seçilenleri purge et",
        "en": "Purge selected"},
    "purge.found": {"tr": "%d ana rapor bulundu (%d tanesi kişisel klasörde, %d tanesi başka rapora kaynak).",
        "en": "%d main reports found (%d in personal folders, %d feed another report)."},
    "purge.will_skip": {"tr": ", atlanacak", "en": ", will be skipped"},
    "purge.selected": {"tr": "%d seçili",
        "en": "%d selected"},
    "purge.stopping": {"tr": "Durduruluyor; süren rapor tamamlanacak.",
        "en": "Stopping after the current report."},
    "purge.report": {"tr": "Sonuç dosyası: %s",
        "en": "Result file: %s"},
    "purge.no_backup_env": {"tr": "Yedek alınamıyor, o yüzden başlatılmadı.\n\n%s\n\nYedeksiz devam etmek için yedek kutusunu kaldırın.",
        "en": "A backup cannot be made, so nothing was started.\n\n%s\n\nClear the backup box to go on without one."},
    "purge.confirm_title": {"tr": "Purge onayı",
        "en": "Confirm purge"},
    "purge.confirm": {"tr": "%d raporun saklı verisi %s sunucusunda kalıcı olarak silinecek.\n\n• Raporu yenilemeden açanlar boş görür.\n• Raporun değişme tarihi yenilenir: 'yalnız değişenleri taşı' bu raporları da taşır.\n• Zamanlanmış kopyalara dokunulmaz.",
        "en": "The saved data of %d reports on %s will be permanently removed.\n\n• Anyone opening a report without refreshing sees it empty.\n• The change date is updated, so 'move only changes' will include these reports.\n• Scheduled instances are not touched."},
    "purge.confirm_backup": {"tr": "Önce yedek alınır; yedeği alınamayan rapora dokunulmaz:\n%s",
        "en": "A backup is saved first; a report without one is skipped:\n%s"},
    "purge.confirm_nobackup": {"tr": "YEDEK ALINMAYACAK. Bu işlem geri alınamaz.",
        "en": "NO BACKUP will be made. This cannot be undone."},

    # ---------------------------------------------------------- sayfa adlari
    # Sayfa artik dort yontem sunuyor; biri hicbir sey indirmeden dogrudan
    # hedef CMS'e tasiyor. "CMS'ten Indir" basligi o yontemi gizliyordu.
    "cms.page_title": {"tr": "CMS: taşı ya da indir",
                       "en": "CMS: move or download"},

    # Ana sayfadaki kisayol satiri: digerlerinde aciklama var, burada yoktu.
    "home.restore.title": {"tr": "CMS'e Geri Yükle", "en": "Restore to CMS"},
    "home.restore.desc": {
        "tr": "İndirilmiş göç paketlerini hedef sisteme yükleyin.",
        "en": "Import downloaded migration packages into the target system."},

    # Tk metinlerinde anlamı OK İŞARETİ taşıyordu ("⬆ Dışa", "⬇ İçe").
    # Simgeler artık ayrı çizildiği ve metnin başındaki kopya ayıklandığı
    # için geriye tek başına anlamsız bir sözcük kalıyordu.
    "uni2.export_btn": {"tr": "Dışa Aktar (.wiuni)", "en": "Export (.wiuni)"},
    "uni2.import_btn": {"tr": "İçe Aktar (.wiuni)", "en": "Import (.wiuni)"},
    "df2.export": {"tr": "Dışa Aktar", "en": "Export"},

    # Kısa düğme adları — tam açıklama ipucunda durur.
    "common.file": {"tr": "Dosya", "en": "File"},
    "common.folder": {"tr": "Klasör", "en": "Folder"},

    # ------------------------------------------------------------- komutlar
    "palette.title": {"tr": "Komut kutusu (Ctrl+K)",
                      "en": "Command box (Ctrl+K)"},

    # ------------------------------------------------------------- iletiler
    "dlg.busy_confirm": {
        "tr": "Devam eden bir iş var. Yine de kapatılsın mı?",
        "en": "A job is still running. Close anyway?"},
    "uni.import_ok": {"tr": "Universe bilgisi yüklendi",
                      "en": "Universe information loaded"},
})
