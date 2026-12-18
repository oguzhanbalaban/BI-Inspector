# PowerDesigner modelleriyle ilişkilendirme

> **Durum: UYGULANDI** (2026-08-30). Biçim, kurumun **gerçek modelleriyle**
> doğrulandı: 49 `.pdm` dosyası · 123 tablo · 2 564 kolon · 411 yabancı anahtar
> (PowerDesigner 16.7, hedef SAP IQ 16.0). Okuma süresi 0,2 sn.
>
> Kod: `parser/pdm.py` (okuyucu) · `parser/lint.py::check_model` (tutarsızlıklar)
> · Etki Analizi ▸ **Model** sekmesi · `cli model` komutu

---

## Doğrulanan biçim

`.pdm` dosyası XML'dir ve `<?PowerDesigner … signature="PDM_DATA_MODEL_XML"?>`
başlığı taşır; üç ad alanı kullanır: `o` (nesne), `a` (öznitelik), `c` (koleksiyon).

| Nesne | Okunan alanlar |
|-------|----------------|
| `o:Table` | `a:Name`, `a:Code`, `a:Comment`, `c:Columns`, `c:Keys`, `c:PrimaryKey`, `c:Owner` |
| `o:Column` | `a:Name`, `a:Code`, `a:DataType`, `a:Length`, `a:Column.Mandatory` |
| `o:Key` | `c:Key.Columns` → `<o:Column Ref="oNNN"/>` |
| `o:Reference` (FK) | `a:Cardinality`, `c:ParentTable`, `c:ChildTable`, `c:Joins/o:ReferenceJoin` |

**Ölçülen üç tuzak:**

1. **`Name` ≠ `Code`.** Gerçek örnek: `Name="KlavuzId"`, `Code="KLAVUZID"`;
   `Name="Adı"`, `Code="AD_"`. Veri tabanında ve universe SQL'inde **Code**
   geçer — eşleşme onunla yapılır, `Name` yalnız etiket olarak saklanır.
2. **FK uçları `o:Shortcut` olabilir** (başka modeldeki tabloya gönderme).
   Yalnız `o:Table` aranırsa 411 FK'nin üst kolonu boş gelir.
3. **Aynı tablo birden çok modelde** geçer (DWH'de boyutlar her konu alanına
   girer). Kolon sayısı en çok olan tanım kazanır; ilk göreni almak eksik
   tanımı sabitler.

---
## Kısa cevap

**Evet, ilişkilendirilebilir — ve bağlantı noktası zaten elimizde.**

Uygulama universe SQL'inden `tablo.kolon` çıkarıyor; PowerDesigner'ın **fiziksel
modeli (PDM)** de tablo/kolon üzerine kurulu. İkisi aynı adları kullandığı sürece
birleştirme doğal:

```
PowerDesigner PDM          bu uygulama
─────────────────          ─────────────────────────────────────────────
Tablo, Kolon        ←→     column_ref (table_name, column_name)
FK (Reference)      ←→     universe join'leri (left, right, cardinality)
Kolon açıklaması    ─→     universe nesnesinin açıklamasını zenginleştirir
                    ─→     universe nesnesi → sorgu → rapor → CMS klasörü
```

Bu birleşince ortaya **veri tabanından rapora kadar tek zincir** çıkar:

```
PD modeli (tablo.kolon, FK, açıklama)
      → universe nesnesi → sorgu nesnesi → rapor → blok/değişken → CMS klasörü
```

Bugün zincirin sol ucu "veri tabanında böyle bir kolon var" seviyesinde;
PD ile birleşince **"bu kolon modelde şu varlığın şu özniteliği, açıklaması şu,
şu tabloya FK ile bağlı"** seviyesine çıkar.

---

## Bizde hazır olan taraf

Bu kısım **ölçülmüştür**, elimizde duruyor:

| Veri | Nerede |
|------|--------|
| `tablo.kolon` göndermeleri (universe SQL'inden, `@Select` açılmış) | `store.column_ref`, `parser/sqlrefs` |
| Tablo üst verisi: `name, kind, owner, qualifier, description, expression, aliasOf, primaryKey[]` | `UniverseInfo.table_infos` |
| Kolon üst verisi: `name, dataType, nullable, signed, visible, primaryKey` | `table_infos[].columns` |
| Join'ler: `left, right, cardinality, outerType, shortcut, expression` | `UniverseInfo.joins` |
| Kolondan rapora tam zincir | `store.v_lineage` görünümü |
| Tarihli anlık görüntüler | `store.snapshot` |

Yani PD tarafını okuyabilirsek, birleştirme için **yeni bir altyapı gerekmiyor**;
depoya bir tablo daha eklemek yetiyor.

---

## PowerDesigner tarafı — ne okunacak

### Hangi model?

| Model | Uzantı | Bize yarar mı |
|-------|--------|---------------|
| **PDM** — Physical Data Model | `.pdm` | ✅ **Asıl hedef.** Fiziksel tablo/kolon adları, FK'ler, veri tipleri |
| LDM — Logical | `.ldm` | Kısmen: varlık/öznitelik adları iş dilinde; PDM'e eşleniyorsa köprü olur |
| CDM — Conceptual | `.cdm` | Dolaylı: iş terimleri sözlüğü olarak değerli, kolon eşleşmesi yok |
| OOM / BPM | `.oom`, `.bpm` | Hayır |

### Erişim yolları (kolaydan zora)

1. **DDL betiği** (`Database ▸ Generate Database`) — en düşük riskli yol.
   PD'nin ürettiği `CREATE TABLE` betiği ayrıştırılır. Kolon açıklamaları
   (`COMMENT ON`) da çıkar. **Biçim doğrulaması gerektirmez**, SQL'dir.
2. **Excel/CSV dışa aktarma** (PD'nin liste raporları) — tablo/kolon/açıklama
   düz tablo olarak alınır. En hızlı sonuç, en az kod.
3. **`.pdm` dosyasını doğrudan okumak** — ✅ **seçilen yol.** `parser/pdm.py`
   bunu yapıyor; yapı yukarıda anlatıldığı gibi gerçek dosyalarla doğrulandı.
   Klasör verilir, alt klasörler dâhil bütün `.pdm`'ler okunup birleştirilir.
4. **PowerDesigner Repository** — çok kullanıcılı depo; API/ODBC erişimi gerekir.
   En güncel veriyi verir; henüz yapılmadı.

> Başlangıçta 1 ya da 2 öneriliyordu (biçim riski taşımadıkları için). Gerçek
> dosyalar gelince 3'ün riski kalmadı: yapı okundu, doğrulandı, testle kilitlendi.
> DDL/Excel yolu artık gereksiz.

---

## Senaryolar

### 1. Modeli lineage'a bağla — ✅ **YAPILDI**

**Ne verir:** Etki analizinde bir kolona bakarken modeldeki açıklaması, veri tipi,
hangi varlığa ait olduğu görünür. Bugün kolon yalnız bir addan ibaret.

**Gereken:** PD'den tablo/kolon/açıklama listesi (DDL ya da Excel yeter) +
depoya `model_column` tablosu + `v_lineage`'a join.

**Zorluk:** Düşük. **Değer:** Orta-yüksek (veri sözlüğü kalitesi).

---

### 2. Ters yön etki analizi — ✅ **YAPILDI**

**Ne verir:** Bugün cevaplanamayan soru bu. Veri tabanı tasarımcısı modelde bir
kolonu kaldırmadan önce BI tarafındaki etkiyi göremiyor. Bizde `impact_of_column`
zaten var; eksik olan tek şey **modelden gelen kolon listesi**.

**Gereken:** Senaryo 1'in verisi + PD kolon listesini `impact_of_column`'a
besleyen bir toplu rapor ("model kapsamı raporu").

**Zorluk:** Düşük (altyapı hazır). **Değer:** ⭐ **En yüksek.** Bu, uygulamayı
BI ekibinin aracı olmaktan çıkarıp **veri tabanı ekibinin de aracı** yapar.

---

### 3. Model ↔ universe tutarlılık denetimi — ✅ **YAPILDI** (5 denetim)

**Ne verir:** Dört tür bulgu:

| Bulgu | Anlamı |
|-------|--------|
| Universe SQL'inde geçen ama **modelde olmayan** kolon | Model eskimiş ya da universe kırık |
| Modelde olan ama **hiçbir universe'de kullanılmayan** tablo/kolon | Ölü şema — BI hiç dokunmuyor |
| **FK var, join yok** | Universe tasarımcısı ilişkiyi kaçırmış olabilir |
| **Join var, FK yok** | Modelde tanımsız ilişki; kardinalite denetlenemiyor |

Son ikisi özellikle değerli: bugünkü lint "kardinalitesi tanımsız join"i
yakalıyor ama **doğru kardinalitenin ne olduğunu** bilmiyor — model biliyor.

**Gereken:** PD'den FK'ler (`Reference`) + mevcut `lint.py`'ye dört yeni denetim.

**Zorluk:** Orta. **Değer:** Yüksek.

---

### 4. Uçtan uca veri sözlüğü — ⏳ kısmen (model kolonları listeleniyor, Excel'e girmedi)

**Ne verir:** Tek belgede: model açıklaması → fiziksel kolon → universe nesnesi →
hangi raporlarda → kim kullanıyor. Devir teslim ve yeni gelen için birinci
kaynak. `reporting.py` zaten 8 sayfalık Excel üretiyor; PD sayfası eklenir.

**Zorluk:** Düşük (senaryo 1'in üstüne). **Değer:** Orta-yüksek.

---

### 5. Model değişikliğini önceden sınama — ⏳ yapılmadı

**Ne verir:** İki PD sürümünü karşılaştırıp *"bu model değişikliği hangi raporları
etkiler"* sorusunu **değişiklik yapılmadan önce** cevaplamak. `diff.py` ve depo
zaten tarihli karşılaştırmayı yapıyor; PD anlık görüntüsü de aynı depoya yazılır.

**Zorluk:** Orta-yüksek. **Değer:** Yüksek (değişiklik güvenliği).

---

## Asıl risk: adlar tutmayabilir

Senaryoların hepsi **`tablo.kolon` adlarının iki tarafta aynı olmasına** dayanıyor.
Pratikte tutmama sebepleri:

| Sorun | Neden olur | Çözüm |
|-------|-----------|-------|
| **Name ≠ Code** | PowerDesigner'da her nesnenin *Name* (iş dili) ve *Code* (fiziksel) alanı ayrıdır. Eşleşme **Code** ile yapılmalı | Okurken `Code` alanını al |
| **Şema/owner öneki** | Universe `dbo.SATIS`, model `SATIS` (ya da tersi) diyebilir | Bizde `owner`/`qualifier` alanları zaten var; karşılaştırmada normalize et |
| **Alias tablolar** | Universe'te `SATIS_2` aslında `SATIS`; modelde karşılığı yok | `resolve_aliases` zaten kaynağa çeviriyor — eşleşmede **kaynak tabloyu** kullan |
| **Türetilmiş tablo** | Universe'teki tablo aslında bir alt sorgu; modelde yok | Bunları ayrı işaretle, "eşleşmedi" deme |
| **Görünüm (view)** | Universe view kullanıyor, model yalnız temel tabloları içeriyor | View tanımını da modele almak gerekir |
| **Büyük/küçük harf ve Türkçe** | `İ`/`ı` tuzağı | `parser/textnorm.fold` zaten çözüyor — yeniden yazma |

> Bu yüzden eşleşme **kesin/olası/eşleşmedi** olarak derecelendirilmeli —
> tıpkı rapor↔universe eşleştirmesinde yaptığımız gibi. Uydurma eşleşme,
> eksik eşleşmeden kötüdür.

---

## Başlamadan doğrulanacaklar

Gerçek bir `.pdm` (ya da DDL çıktısı) elde edilir edilmez:

- [ ] Model **PDM** mi, LDM mi? Fiziksel tablo adları var mı?
- [ ] Dosya XML olarak açılabiliyor mu, yoksa ikili mi?
- [ ] Tablo/kolon **Code** değerleri, universe SQL'indeki adlarla **birebir** mi?
      (10 kolonluk bir örnekle elle karşılaştırın — bu tek adım fizibiliteyi belirler)
- [ ] Şema/owner öneki iki tarafta nasıl yazılmış?
- [ ] Modelde kolon açıklaması (`Comment`) dolu mu? Boşsa senaryo 1 ve 4 değer kaybeder
- [ ] FK'ler (`Reference`) tanımlı mı? Değilse senaryo 3'ün yarısı düşer
- [ ] Universe'ün kullandığı tablolar modelde var mı, yoksa universe **başka bir
      şemaya/DWH'ye** mi bakıyor? (Bu, en sık çıkan sürpriz)

---

## Önerilen ilk adım

En küçük değerli parça, tek oturumda bitecek büyüklükte:

1. PD'den **tablo/kolon/açıklama** listesini CSV olarak al (DDL de olur)
2. `parser/model.py` — bu listeyi okuyan küçük bir çözümleyici
3. Depoya `model_column` tablosu + `v_lineage`'a sol join
4. **Model Kapsamı** raporu: modeldeki her kolon için "kaç universe nesnesi,
   kaç rapor" — yani **senaryo 2'nin cevabı**
5. `lint`'e iki denetim: *modelde olmayan kolon*, *hiç kullanılmayan model kolonu*

Bu adım `.pdm` ayrıştırıcısı gerektirmez, dolayısıyla **biçim riski taşımaz**.
Değer görülürse `.pdm`/Repository yolu sonra eklenir.

---

## Gereken girdiler (özet)

| # | Ne | Kim verir | Olmazsa |
|---|----|-----------|---------|
| 1 | Gerçek bir `.pdm` ya da DDL/CSV çıktısı | Veri tabanı / modelleme ekibi | Hiçbir senaryo başlayamaz |
| 2 | Universe'ün baktığı şema adı | BI ekibi | Ad eşleşmesi kurulamaz |
| 3 | 10 kolonluk örnek karşılaştırma | Birlikte, 15 dakika | Fizibilite belirsiz kalır |
| 4 | (Senaryo 5 için) iki farklı tarihli model sürümü | Modelleme ekibi | Yalnız senaryo 5 düşer |

**Not:** 1–3 olmadan kod yazmak, bu depoda daha önce pahalıya patlamış bir hatayı
tekrarlamak olur.
