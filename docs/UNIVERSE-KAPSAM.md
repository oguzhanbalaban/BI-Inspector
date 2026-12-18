# `.unx` içeriği — ne okuyoruz, ne okumuyoruz?

Bu dosya bir **denetim** sonucudur: SAP Semantic Layer SDK'sının sunduğu
alanlar `javap` ile tek tek çıkarılıp uygulamanın okuduklarıyla karşılaştırıldı
(2026-08-26). Amaç "acaba bir şey atlıyor muyuz?" sorusunu tahminle değil
listeyle cevaplamak.

> **Hepsi CMS oturumu ister.** LCMBIAR'dan çıkan `.unx` şifreli olduğu için
> tek başına yetmez; Universe'ler sayfasında **🔓 İçeriği Oku (CMS)**
> yapılmadan bu alanların hiçbiri gelmez.

---

## ✅ Okunuyor ve gösteriliyor

### Business layer — nesneler
| Alan | Nerede görünür |
|------|----------------|
| Klasör ağacı, ad, tür (Dimension/Measure/Attribute/Filter) | Nesneler sekmesi |
| `SELECT` / `WHERE` ifadesi | Nesneler ▸ SELECT/WHERE |
| Veri tipi, agregasyon (projection) | Nesneler |
| **Açıklama** | Nesnenin altında 🛈 satırı |
| **Durum** (aktif/gizli/kullanımdan kalkmış) | Notlar ⏻ |
| **Erişim düzeyi** (Public…Confidential) | Notlar 🔐 |
| **Sonuçta / koşulda / sıralamada kullanılabilir mi** | Notlar ⊘ |
| **İlişkili değer listesi (LOV)** | Notlar ☰ |
| **Coğrafi boyut** | Notlar 🌍 |
| **Measure yüksek hassasiyet** | Notlar ¹⁰ |
| **Filtre: zorunlu / universe'e / LOV'a uygulı** | Notlar ❗ |
| Teknik bilgi, mapping, lineage | JSON'da (`technical`, `mapping`, `lineage`) |

### Business layer — universe düzeyi
| Alan | Nerede görünür |
|------|----------------|
| **Açıklama** | Bilgi ▸ Universe Ayarları |
| **Satır sınırı** (varsa değeriyle) | Bilgi ▸ Universe Ayarları |
| **Sorgu süre sınırı** | Bilgi ▸ Universe Ayarları |
| **Alt sorgu / birleşik sorgu izinleri** | Bilgi ▸ Universe Ayarları |
| **Görünümler** (business layer views) | Bilgi ▸ Universe Ayarları |
| **İstemler / parametreler** (prompt metni, tip, çok değerli, yalnız listeden) | Bilgi ▸ İstemler |
| **Değer listeleri (LOV)** | Bilgi ▸ Değer Listeleri |
| **Gezinme yolları (özel hiyerarşiler)** | Bilgi ▸ Gezinme Yolları |
| **Toplama uyumsuzlukları** | Bilgi ▸ Toplama Uyumsuzlukları |

### Data foundation
| Alan | Nerede görünür |
|------|----------------|
| Tablolar, kolonlar, veri tipleri | Tablolar sekmesi + Şema |
| **Tablo türü**: database / türetilmiş / alias / federated | Şema kutu rozeti |
| **Owner / qualifier / açıklama** | Şema ▸ sağ panel |
| **Türetilmiş tablo SQL'i**, **alias kaynağı** | Şema ▸ sağ panel |
| **Alias tablonun kolon/PK/owner bilgisi** | Kaynak tablodan devralınır (`AliasTable` yalnız `getAliasedTable()` verir); sağ panelde ↗ ile işaretlenir |
| **Birincil anahtar** | 🔑 Şema kutusunda + sağ panel |
| **Kolon kısıtları**: nullable, signed, visible | Şema ▸ sağ panel |
| **Hesaplanan kolon + ifadesi** | JSON'da (`calculated`, `expression`) |
| **Join'ler**: sol/sağ tablo, ifade, kardinalite, outer tür, shortcut | Şema çizgileri + sağ panel |
| **Görünümler**: Master View + adlandırılmış görünümler, her birinin tablo alt kümesi | Data Foundation sayfası — sekmeler |
| **IDT tablo konumları** (`TableView` x/y/genişlik) | Data Foundation — birebir aynı yerleşim |
| **DF ayarları**: kartezyen çarpım, çoklu SQL, nötr join izinleri | Data Foundation ▸ bilgi şeridi |
| **Context'ler** | Şema ▸ context süzgeci |

### Arşivden (CMS'siz, LCMBIAR'ın kendisinden)
Ad, CUID, CMS klasörü, veri bağlantısı adı, data foundation dosya adı,
sahip, oluşturma/güncelleme tarihi, boyut, tür.

---

## ❌ Henüz okunmuyor

Bunlar SDK'da **var** ama uygulamaya alınmadı. İhtiyaç olursa eklenebilir:

| Alan | Sınıf | Neden ertelendi |
|------|-------|-----------------|
| **Güvenlik profilleri** (veri/iş güvenliği, satır kısıtları, tablo & bağlantı eşlemeleri, atanan kullanıcı/grup) | `security.*`, `CmsSecurityService` | Ayrı bir CMS servisi; kendi başına bir "Güvenlik" sayfası ister |
| **Bağlantı ayrıntıları** (sürücü, sunucu, veritabanı, havuz ayarları) | `connection.*` | Şu an yalnız bağlantı **adı** alınıyor. Ayrıntılar altyapı bilgisi içerir |
| **Değer listesi içeriği** (statik satırlar, LOV sorgusu, kolonları) | `StaticLov`, `SQLQueryLov`, `LovColumn` | Ad/tür alınıyor, içerik alınmıyor |
| **Parametre varsayılan cevabı** | `Answer`, `TypedValue` | Tip ağacı derin; istem tanımı yeterli görüldü |
| **Biçimlendirme** (sayı/tarih biçimi, renk, görüntü biçimi) | `NumberFormat`, `DateTimeFormat`, `DisplayFormat`, `FormatColor` | Sunum ayrıntısı; envanter için değeri düşük |
| **Özel özellikler** | `commons.Customizable` | Kurumsal kullanımda çoğu zaman boş |
| **Bütünlük denetimi** (IDT "Check Integrity" kuralları) | `checkintegrity.*` | Okuma değil, **çalıştırma** gerektirir |
| **OLAP universe'ler** | `OlapBusinessLayer`, `OlapConnection` | Elimizdeki universe'ler ilişkisel; test verisi yok |
| **Çok kaynaklı (multisource)** | `MultiSourceDataFoundation`, `FederatedTable` | Tablo türü olarak görünür ama kaynak eşlemesi alınmıyor |

---

## Nasıl doğrulandı

1. SL SDK jar'larındaki `com.sap.sl.sdk.authoring.*` paketleri tarandı —
   13 paket, 250+ sınıf.
2. Değerli görünen arayüzler `javap` ile açıldı; getter imzaları **tahmin
   edilmedi**, okundu.
3. Eklenen her alan `writeJson` izole edilip sahte veriyle çalıştırılarak
   sınandı (tırnak/ters bölü kaçışı dahil) — üretilen JSON `json.load` ile
   ayrıştırıldı.
4. Arayüz gerçek bir arşivle açılıp alanların göründüğü doğrulandı.

**Not:** SDK bir getter'ı desteklemezse diye her alan ayrı `try` içinde
okunuyor; biri patlarsa gerisi düşmüyor.
