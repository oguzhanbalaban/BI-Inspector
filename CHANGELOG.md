# Değişiklik günlüğü

Bu depo, uygulamanın paylaşım için yayımlanan sürümlerini taşır. Geliştirme
ayrı bir depoda sürer; burada yalnız aşama sürümleri görünür.

## v2.6.0 — 2026-12-18

- Uygulamanın adı artık **BI-Inspector** (eski adı: WebI Rapor Analiz).
  Dosya adları: `BI-Inspector-Kurulum.exe`, `BI-Inspector-klasor-surumu.zip`.
- Ayarlarınız kaybolmaz: ayar klasörü eski adda kalır
  (`%APPDATA%\WebiRaporAnaliz`).
- Kurulum, eski adla kurulmuş sürümü ve kısayollarını kendiliğinden kaldırır.
- **Yardım → Hakkında** penceresi ve exe dosya özelliklerinde sürüm bilgisi.

## v2.5.4 — 2026-12-18 (ilk açık sürüm)

**Rapor çözümleme**

- `.wid`, `.biar` ve `.lcmbiar` dosyalarından rapor, sorgu, universe, nesne
  (dimension / measure / detail), filtre, değişken ve sekme envanteri.
- Dosyalar arası çapraz eşleme: bir arşivde çözülemeyen universe, diğer
  dosyalardan çözülür.
- Lineage ve etki analizi: bir tablo/kolon/nesne değişirse hangi raporlar
  etkilenir; çekilip kullanılmayan nesneler.
- Excel / CSV / Word dışa aktarma, ortak depo (SQLite) ve komut satırı.

**CMS**

- Raporları CMS'ten doğrudan indirme (klasör seçerek, artımlı).
- Universe içeriğini (tablo, kolon, join, veri temeli) Semantic Layer SDK ile
  okuma.

**Ortam göçü (BI 4.x → BI 2025)**

- Klasör başına ayrı Promotion Management işi: LCMBIAR üretme, geri yükleme
  ya da dosya üretmeden kaynaktan hedefe doğrudan taşıma.
- Göçten önce plan ekranı; yetki ve içerik seçenekleri ayrı ayrı seçilir.
- Yarıda kalan göç kaldığı yerden sürer; tamamlanan işler yeniden gönderilmez.
- `Partial Success` dönen işte nesne dökümü okunur: hangi nesne neden gitmedi,
  kök sebep ile ona bağlı düşenler ayrılır.
- Göç bitince net durum: işlerin kendi nesnelerinden kaçı gitti, bağımlılık
  olarak gelip hiçbir işte geçemeyenler hangileri.

**Arayüz**

- Qt 6 (PySide6): sol gezinme, komut paleti, açık/koyu tema, ölçekleme,
  Türkçe / İngilizce. Eski Tk arayüzü `--klasik` ile durur.
