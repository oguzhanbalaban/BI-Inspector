# Değişiklik günlüğü

Bu depo, uygulamanın paylaşım için yayımlanan sürümlerini taşır. Geliştirme
ayrı bir depoda sürer; burada yalnız aşama sürümleri görünür.

## v2.8.1 — 2026-12-30

**Yeni: Purge sekmesi**

- Seçilen ya da bütün Web Intelligence ana raporlarının sakladığı veriyi
  toplu boşaltır. Önce listeler; «Dene» her şeyi yapar ama kaydetmez; gerçek
  işlem ayrıca onaylatılır. Zamanlanmış kopyalara dokunmaz.
- Yenilenemeyen sorgusu olan, başka rapora veri kaynağı olan, yedeği
  alınamayan ya da listelendikten sonra değişmiş raporları atlar.
- BI 2025 laboratuvarında rapor kopyaları üzerinde denendi. **BI 4.3'te
  denenmedi:** önce «Dene»yi, sonra tek bir rapor kopyasını kullanın.
- Kaydetmek raporun değişme tarihini yeniler: «yalnız değişenleri taşı» bu
  raporları da taşır. Göç sürüyorsa önce onu bitirin.

**Düzeltildi**

- Dosya menüsünden Excel'e ve CSV'ye aktarma çalışmıyordu.
- CMS'ten `.wid` indirme boş dosya üretiyordu.
- «Durdur», yardımcı program sessiz beklerken etkisizdi.

## v2.7.0 — 2026-12-18

**Tam göçten sonra: yalnız değişenleri taşı**

- Göç yöntemlerinde *«Yalnız şu tarihten sonra değişenleri taşı»* kutusu
  (konsolda `cms-goc --degisenler TARIH`): kaynakta o tarihten sonra
  oluşturulan ya da değişen raporları, zamanlamaları, klasörleri ve
  universe'leri bulur, adlarıyla gösterir ve yalnız onları taşır.
- Universe'ler kendi değişim tarihleriyle yakalanır ve ayrı bir işte gider.
  Değişen bağlantılar taşınmaz, yalnız bildirilir.
- Kaynakta silinen nesneler (Geri Dönüşüm Kutusu) listelenir; hedefte elle
  silinir.
- Her koşunun kayıtları ayrı bir `fark-…` klasörüne yazılır; değişenlerin
  tam listesi `FARK-DEGISENLER.md` dosyasındadır.
- Koşu eksiksiz biterse bir sonraki koşunun tarihi kendiliğinden önerilir.
  İlk koşuda tarih, tam göçün kayıtlarından önerilir ve onaylatılır.
- Düzeltme: seçilen klasörün altında yalnız Excel/PDF/yayın duran klasörler
  klasör listesinde görünmediği için plana girmiyordu; artık kapsama alınır.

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
