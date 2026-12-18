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
