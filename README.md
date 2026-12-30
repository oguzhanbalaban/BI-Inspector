# BI-Inspector

**Geliştiren:** Oguzhan Balaban · [LinkedIn](https://www.linkedin.com/in/balabanoguzhan/) · [ogzhnblbn41@gmail.com](mailto:ogzhnblbn41@gmail.com)

> **English:** BI-Inspector is a Windows desktop tool for SAP BusinessObjects.
> It parses Web Intelligence reports (`.wid`, `.biar`, `.lcmbiar`) into an
> inventory of universes, queries and objects, shows lineage and impact
> (which reports break if a table, column or object changes), and migrates
> content between environments (BI 4.x → BI 2025) one folder at a time through
> Promotion Management, with resume and a per-object failure report. The UI is
> available in Turkish and English; this documentation is in Turkish.

SAP BusinessObjects **Web Intelligence (.wid)** raporlarını çözümleyip her raporda
kullanılan **universe**, **dimension** ve **measure** nesnelerini tablolar hâlinde
gösteren masaüstü uygulaması.

Uygulamayı açar, bir dosya/klasör seçer ve "Analiz Et"e basarsınız; hangi
universe'ten hangi nesnelerle hangi raporun oluşturulduğunu tek ekranda görürsünüz.
Sonuçları Excel/CSV'ye aktarabilirsiniz.

Ayrıca CMS'e bağlanıp raporları doğrudan indirebilir ve bir BO ortamındaki
içeriği **klasör başına ayrı LCMBIAR paketi** hâlinde çıkarıp başka bir ortama
adım adım taşıyabilirsiniz — universe, yetki, grup ve zamanlamalarıyla
birlikte. Bkz. [Ortam göçü](#ortam-göçü--klasör-başına-lcmbiar-göç-paketleri).


---

## İndir (kurulum gerekmez)

Hazır uygulama **[Releases](https://github.com/oguzhanbalaban/BI-Inspector/releases/latest)**
sayfasındadır. Python kurulu olmayan makinelerde de çalışır.

| Dosya | Ne zaman |
|-------|----------|
| **`BI-Inspector-Kurulum.exe`** | **Normalde bunu indirin.** Kurar, Başlat menüsüne ve masaüstüne kısayol koyar. |
| `BI-Inspector-klasor-surumu.zip` | Kurulum istemiyorsanız ya da kurumsal antivirüs (Symantec/SEP) kuruluma karışıyorsa. Zip'i bir klasöre açın, içindeki `BI-Inspector.exe`'ye çift tıklayın — klasörün tamamı bir arada durmalı. |

Windows "bilinmeyen yayıncı" uyarısı verirse **Daha fazla bilgi → Yine de çalıştır**
deyin (uygulama imzalı değildir). Açılmazsa: [CALISTIRMA.md](docs/CALISTIRMA.md).

> İkili dosyalar depoda tutulmaz (depoyu şişirmemek için), yalnızca Releases'te
> yayımlanır. Kendiniz üretmek için aşağıdaki *Exe üretme* bölümüne bakın.

---

## Desteklenen girdiler

| Girdi | Durum | Açıklama |
|-------|-------|----------|
| **`.wid`** (tek dosya) | ✅ Tam destek | Tüm nesneler okunur |
| **Klasör** | ✅ Tam destek | İçindeki tüm `.wid` **ve** `.biar`/`.lcmbiar` dosyaları (alt klasörler dâhil) birlikte çözümlenir; **dosyalar arası çapraz eşleme** yapılır — bir arşivde çözülemeyen universe, diğer dosyalardan çözülür |
| **`.lcmbiar`** (Promotion Mgmt) | ✅ Tam destek | İçindeki WID'ler çıkarılır (aşağıya bakın) |
| **`.biar`** | ✅ Tam destek | Gömülü `.wid`'ler çıkarılır |

### Kalıcı universe eşlemesi (`universe_map.json`)

Bazı raporların universe adı yalnızca şifreli DP_DSL akışında saklanır ve o
universe'ü adıyla kullanan başka rapor da yoksa hiçbir arşivden çözülemez
(uygulamada `(çözülemedi — CUID: …)` görünür). Bunun için kalıcı eşleme dosyası vardır:

```
%APPDATA%\WebiRaporAnaliz\universe_map.json
```

- **Otomatik öğrenme:** Her analizde çözülen CUID → ad eşleşmeleri bu dosyaya
  yazılır ve sonraki analizlerde (başka arşivlerde bile) otomatik kullanılır.
- **Elle besleme:** Çözülemeyen CUID'ler "Notlar" sekmesinde listelenir. CMC'de
  CUID'i aratıp universe adını bulun ve dosyaya bir satır ekleyin — kalıcı çözülür:
  `"<CUID>": "[Universes]/<Klasör>/<UniverseAdı>.unx"`

### LCMBIAR desteği

Promotion Management ile üretilen **`.lcmbiar`** dosyası iç içe ZIP yapısındadır:

```
dosya.lcmbiar (dış ZIP)
 ├─ BusinessObjects.xml         (dış indeks: klasörler + LCMJob)
 ├─ <LCMJobCUID>.001..00N       (biri iç BIAR ZIP'idir)
 └─ meta-info.properties
        └─ <LCMJobCUID>.005 (iç BIAR ZIP)
             ├─ BusinessObjects.xml   (iç indeks: klasörler + Webi nesneleri)
             ├─ <WebiCUID>.001        (HAM .wid baytları — kendisi bir ZIP)
             └─ meta-info.properties
```

Uygulama (wiiisdom/**biar-manager** mantığıyla) tüm ZIP seviyelerinde gezinip ham
`.wid` baytlarını bulur ve standart WID çözümleyicisine verir — arşivin tamamını
"çözmeye" gerek yoktur. Ayrıca `BusinessObjects.xml` indeksinden şunlar da elde edilir:

- **Gerçek rapor adı** (CMS'teki `SI_NAME` — `.wid` dosyasının içinde bulunmaz)
- **CMS klasör yolu** (`ParentCUID` zinciriyle, örn. `Satış/Planlama/Aylık Raporlar`)

> Bazı "güvenli" (şifreli) promotion çıktılarında iç BIAR yerine yüksek entropili
> şifreli bir akış bulunur; böyle bir dosyada WID bulunamaz ve "Notlar" sekmesinde
> açıklama gösterilir. Bu durumda raporları şifresiz dışa aktarın ya da doğrudan
> `.wid` alın.

---

## Kullanım (kaynaktan çalıştırma)

```powershell
# Bağımlılık (yalnızca Excel dışa aktarma için)
pip install -r requirements.txt

# Çalıştır
.\run.ps1
```

## Exe üretme

```powershell
.\build.ps1                    # klasör sürümü + ZIP + kurulum paketi
.\build.ps1 -SkipInstaller     # kurulum paketini atla (hızlı deneme)
.\build.ps1 -Mode onefile      # tek dosya sürümü
.\build.ps1 -Mode both         # hepsi
```

Bütün çıktılar tek klasörde — `dist\` — toplanır:

| Çıktı | Ne zaman |
|-------|----------|
| `dist\BI-Inspector-Kurulum.exe` | **Başka bir makineye götürüyorsanız bunu kullanın.** Tek dosya; çalıştırınca uygulamayı `%LOCALAPPDATA%\Programs\BI-Inspector` altına kurar, masaüstü ve Başlat menüsü kısayolu ekler, `Kaldir.cmd` bırakır. Yönetici hakkı gerekmez. Sessiz kurulum: `Kurulum.exe /S`. |
| `dist\BI-Inspector\BI-Inspector.exe` | **Uygulama. Önerilen / AV dostu.** Kendini `%TEMP%\_MEIxxxxx` altına açmaz, bu yüzden Symantec gibi ürünlerin "Failed to load Python DLL" hatasına yol açan engeli oluşmaz. Klasörün tamamı taşınır (~75 MB). |
| `dist\BI-Inspector-tekdosya.exe` | Tek dosya (~33 MB), taşıması kolay — ama antivirüs engelleyebilir. Yalnız `-Mode onefile/both` ile üretilir. |
| `dist\BI-Inspector-klasor-surumu.zip` | Kurulum yapmak istemiyorsanız: klasör sürümünün tamamı tek dosyada. Hedefte açın, içindeki exe'ye çift tıklayın. |

> **Exe'yi klasöründen çıkarıp tek başına kopyalamayın.** Yanındaki `_internal` klasörü olmadan *"Failed to load Python DLL"* hatası verir. Sorun çıkarsa klasördeki `Tanila.ps1` sebebi söyler — bkz. [docs/CALISTIRMA.md](docs/CALISTIRMA.md).

PyInstaller kurulu değilse `build.ps1` kendisi kurar. Her iki sürüm de Python
kurulu olmayan makinelerde çalışır.

> Açılışta bir hata olursa uygulama artık sessizce kapanmaz: hatayı bir uyarı
> kutusunda gösterir ve `%APPDATA%\WebiRaporAnaliz\son_hata.log` dosyasına yazar.
> (`--windowed` exe'de konsol olmadığı için önceden hiç iz kalmıyordu.)

---

## Ekranlar

- **Tüm Nesneler:** Tüm raporlardaki nesnelerin tek tablosu. Sütun başlığına
  tıklayarak sıralanır; üstteki *Ara / Tür / Rapor* filtreleriyle daraltılır.
  Measure satırları turuncu vurgulanır.
- **Rapor Ağacı:** Rapor → Sorgu (universe) → Nesne hiyerarşisi; sorgu filtreleri de görünür.
- **Universe Özeti:** Hangi universe'in hangi raporlarda, kaç nesneyle kullanıldığı.
- **Şema Diyagramı / Data Foundation:** Tablolar, join'ler, birincil anahtarlar; IDT'deki konumlarıyla.
- **Etki Analizi:** Lineage, sağlık denetimi, karşılaştırma ve genel arama (aşağıya bakın).
- **Purge:** Seçilen ya da bütün WebI ana raporlarının sakladığı veriyi toplu
  boşaltır; zamanlanmış kopyalara dokunmaz. Önce «Dene» ile kaydetmeden
  çalıştırın. BI 2025 laboratuvarında denendi, BI 4.3'te denenmedi.
- **Notlar:** Şifreli LCMBIAR gibi durumlarda açıklamalar.

---

## Lineage ve Etki Analizi

> **Bu değişikliği yaparsam ne kırılır?** Uygulamanın asıl sorusu budur.

Zincirin tamamı bağlıdır:

```
DB tablo.kolon → universe nesnesi → sorgu nesnesi → rapor → blok/değişken → CMS klasörü
```

**Etki Analizi** sayfası dört sekmeden oluşur:

| Sekme | Ne yapar |
|-------|----------|
| **Etki** | Bir kolon, tablo ya da universe nesnesi seçin; etkilenen universe nesneleri → sorgular → raporlar → CMS klasörleri ağaç olarak açılır. Excel ve HTML'e aktarılır. |
| **Sağlık Denetimi** | Eşleşmeyen rapor nesneleri, belirsiz eşleşmeler, ölü universe nesneleri, şemada karşılığı olmayan kolonlar, çözülemeyen SQL, sorguda çekilip raporda kullanılmayan nesneler, rapor değişkenleri ve **universe kalite denetimi** (önem dereceli). Tamamı 8 sayfalık tek Excel raporuna aktarılır. |
| **Karşılaştırma** | Şu anki analizi kaydedilmiş bir `.wiproj`/`.wiuni` ile karşılaştırır. Var olan raporları etkileyen değişiklikler **ayrı ve başta** listelenir. |
| **Arama** | Envanterin tamamında tek kutudan: rapor, sorgu, nesne, değişken, universe, **SQL metni**, tablo, kolon. |

### Nasıl çalışıyor

- **Eşleştirme** (`parser/lineage.py`): rapor nesnesi ile universe nesnesi
  `identifier` → ad → gevşek ad sırasıyla eşleştirilir. Her eşleşme bir
  **kesinlik derecesi** taşır (*kesin* / *olası*); eşleşmeyen nesne gerekçesiyle
  raporlanır — silinmiş ya da yeniden adlandırılmış bir universe nesnesini
  kullanan rapor, başlı başına bir bulgudur.
- **Kolon düzeyi** (`parser/sqlrefs.py`): `@Select` / `@Where` özyinelemeli açılır
  (döngü korumalı), `@Aggregate_Aware`'in **bütün** seçenekleri taranır,
  `@Prompt` / `@Variable` sahte kolon üretmez. Çözülemeyen SQL **sessizce atılmaz**;
  etki listesinin eksik olabileceği ayrıca uyarılır.
- **Rapor içi katman** (`parser/reportspec.py`): rapor değişkenleri, formüllerinin
  dayandığı nesneler ve nesnelerin bloklarda **fiilen** kullanımı okunur. Böylece
  "sorguda çekiliyor ama raporda kullanılmıyor" ayırt edilir.

> **Tasarım kuralı:** uydurma eşleşme, eksik eşleşmeden kötüdür. Emin olunmayan
> her yerde "bilinmiyor" denir; belirsiz bir eşleşme yüzünden bir nesne asla
> "ölü" ilan edilmez.

---

## Ortak depo (ekipçe kullanım)

Analiz sonucu tek kişinin diskinde kalmasın diye her çalıştırma **tarihli bir
anlık görüntü** olarak ortak bir SQLite dosyasına yazılabilir.

```powershell
python -m webi_inspector.cli kaydet D:\arsiv --depo D:\bi\lineage.db --etiket PROD-2026-08
python -m webi_inspector.cli gecmis --depo D:\bi\lineage.db --trend
python -m webi_inspector.cli fark   son sondan-1 --depo D:\bi\lineage.db
python -m webi_inspector.cli sorgu  --depo D:\bi\lineage.db "SELECT ..."
```

Arayüzden: **Dosya ▸ Depoya Kaydet (paylaşımlı)**

Ne kazandırır:

- **Geçmiş ve trend** — "geçen aya göre ne değişti"
- **Fark**, dosya saklamaya gerek kalmadan anlık görüntü numarasıyla
  (`son`, `sondan-1` ya da etiket)
- **SQL ile sorgulama** — `v_lineage` görünümü zincirin tamamını tek satırda verir:
  tablo.kolon → universe nesnesi → sorgu → rapor → CMS klasörü
- **Power BI / DBeaver** doğrudan bağlanır; lineage'ın kendisi raporlanabilir

> Ortak depoda kaza olmasın diye `sorgu` komutu yalnız `SELECT`/`WITH` çalıştırır.

### Gecelik iş

`tools/zamanlanmis/Saglik-Raporu.ps1` anlık görüntüyü alır, bir öncekiyle
karşılaştırır, kalite denetimini çalıştırır ve Excel raporu üretir.
**Çıkış kodu 2 = dikkat gerektiren bulgu var** — Görev Zamanlayıcı bunu görür.
Kurulum ve e-posta bağlama: [tools/zamanlanmis/README.md](tools/zamanlanmis/README.md)

---

## Komut satırı (zamanlanmış çalıştırma)

Arayüz gerekmez; Tk yüklenmez. Gecelik iş olarak koşturulabilir.

```powershell
python -m webi_inspector.cli analiz  <yol> --rapor cikti.xlsx
python -m webi_inspector.cli fark    eski.wiproj yeni.wiproj
python -m webi_inspector.cli denetim <yol> --yalniz-yuksek
python -m webi_inspector.cli ara     <yol> "ürün kodu"
```

**Çıkış kodu bir kapıdır** — zamanlanmış iş buna bakar:

| Kod | Anlamı |
|-----|--------|
| `0` | Sorun yok |
| `1` | Çalıştırma hatası (dosya yok, okunamadı) |
| `2` | **Bulgu var** — `fark`'ta var olan raporu etkileyen değişiklik, `denetim`'de yüksek önemli bulgu |

Örnek: universe değişikliğini CI'da durdurmak

```powershell
python -m webi_inspector.cli fark prod.wiproj dev.wiproj
if ($LASTEXITCODE -eq 2) { throw "Bu değişiklik var olan raporları etkiliyor" }
```

---

## Proje yapısı

```
BI-Inspector/
├─ README.md                  # giriş noktası
├─ CHANGELOG.md               # sürüm/commit geçmişi
├─ Calistir.bat               # kaynaktan çalıştırıcı (antivirüs dostu)
├─ run.ps1 / build.ps1
├─ requirements.txt
├─ docs/
│  ├─ CALISTIRMA.md           # açılmıyorsa ne yapmalı
│  └─ CMS-GOC.md              # ortam göçü: kurallar ve tuzaklar
├─ src/webi_inspector/
│  ├─ parser/                 # çözümleme mantığı
│  │  ├─ wid.py               #   .wid (ZIP) — asıl mantık
│  │  ├─ biar.py              #   .biar/.lcmbiar + universe çıkarımı
│  │  ├─ models.py            #   Report / Query / WebiObject / UniverseInfo
│  │  ├─ serialize.py         #   proje dosyası (.wiproj)
│  │  ├─ settings.py          #   kalıcı ayarlar (dosya yolları, dil)
│  │  ├─ unimap.py            #   universe CUID→ad kalıcı eşlemesi
│  │  └─ cms_download.py      #   CMS köprüsü (lcm_cli + SDK)
│  ├─ qtui/                   # Qt 6 (PySide6) arayüz — VARSAYILAN
│  └─ ui/                     # Tkinter arayüz (--klasik yedeği)
│     ├─ app.py               #   ana pencere, sayfalar, menüler
│     ├─ i18n.py              #   TR/EN çeviriler
│     ├─ settings_dialog.py   #   Ayarlar penceresi
│     ├─ lcmbiar_editor.py    #   arşiv içeriği görüntüleyici
│     └─ export.py            #   Excel/CSV (kod: ../export.py)
├─ tools/
│  ├─ cms-downloader/         # Java: CMS klasör listesi + indirme
│  ├─ universe-reader/        # Java: universe tablo/kolon (SL SDK)
│  └─ slsdk/README.md         # SAP SDK'yı yeniden üretme adımları
```

## Nasıl çalışıyor (teknik)

Bir `.wid` aslında bir ZIP arşividir. Nesne bilgisi şu akışlardan çıkarılır:

- `Data/C3/DATAPROVIDERS/DP*/DP_Generic`
  - Sorgu adı, universe adı/yolu (`[Universes]/.../X.unx`) ve
    **QuerySpec XML** (UTF-16LE) → sorgudaki nesne listesi ve filtreler.
- `Data/C3/Document_WDMGraph`
  - İkili sözlük kayıtları → her nesnenin **Dimension/Measure** niteliği,
    veri tipi (String/Number/DateTime) ve agregasyon (Sum, …) bilgisi.
- Nitelik için yedek kaynaklar (WDMGraph boş olan belgelerde):
  - QuerySpec `<groupingSets>` → `measuresIdentifiers` / `groupByObjectsIdentifiers`
  - Arşiv genelinde kimlik oylaması: aynı nesne (identifier) başka raporda
    güvenilir kaynakla Measure ise burada da Measure kabul edilir.
- Çok parçalı LCMBIAR (iç BIAR `.005/.006/.007…` diye bölünmüş): tüm parçalardaki
  `BusinessObjects.xml` indeksleri birleştirilir; WID hangi parçada olursa olsun
  adı/klasörü çözülür.

`DP_DSL` akışı (ham SQL) SAP'ye özgü sıkıştırma/şifreleme içerdiğinden okunmaz;
nesne listesi için gerekli değildir.

---

## CMS'ten indirme ("CMS'ten İndir" sekmesi)

Uygulama, CMS'e bağlanıp WebI raporlarını **Promotion Management (`lcm_cli.bat`)
ile LCMBIAR olarak** dışa aktarır. Her seçili klasör için **ayrı bir `.lcmbiar`**
üretilir (BO'yu tek büyük işle yormamak için), sonra hepsi birden analiz edilir.

**Akış**
1. **Klasörleri Getir** — CMS'teki WebI içeren klasörleri (SI_ID + roll-up
   sayımla) hiyerarşik listeler. (Bu adım BOE Java SDK kullanır.)
2. İndirmek istediğiniz klasörleri seçin (üst klasör alt klasörleri kapsar;
   iç içe seçimler otomatik tekilleştirilir). Hiç seçmezseniz tüm WebI tek dosyaya.
3. **İndir** — her klasör için bir `lcm_cli` export job'ı çalıştırır:
   `select * from ci_infoobjects where si_ancestor='<klasörID>' and si_kind='Webi'`
4. **İndirilen klasörü analiz et** — üretilen `.lcmbiar`'ları çözümler.

**Özellikler**
- **Parçalı export:** klasör başına ayrı `.lcmbiar` → küçük, dayanıklı, bir job
  patlarsa diğerleri sürer.
- **Bağımlılıklar kapalı (varsayılan):** `exportDependencies=false` → dosyalar
  çok daha küçük (nesne analizi için universe/connection gerekmez). İsteğe bağlı açılır.
- **LCMBIAR şifresiz** üretilir (parola verilmez) — uygulama okuyabilsin diye.
- Zamanlanmış instance'lar hariç (`si_instance=0` doğal olarak `Webi` sorgusunda).

**Gereksinimler** — sekmede otomatik denetlenir:
- **`lcm_cli.bat`** (SUNUCU bileşeni): `<BOE>\win64_x64\scripts\lcm_cli.bat`.
  Farklı konumdaysa `LCM_CLI` ortam değişkeniyle belirtin. *İstemci-only araç
  kurulumlarında bulunmaz — export sunucuda çalıştırılmalıdır.*
- Klasör listelemek için ayrıca **BOE Java SDK + JVM** (gömülü SAP JVM otomatik
  bulunur; ayrıntı için aşağıya bakın). Yalnız "tümünü export" için SDK gerekmez.

**Güvenlik notu:** `lcm_cli`, kimlik bilgilerini bir **properties dosyasından**
okur (aracın çalışma biçimi budur). Uygulama bu dosyayı geçici konuma yazar,
lcm_cli'ye verir ve **kullanımdan hemen sonra siler**. Parola başka hiçbir yere
kaydedilmez.

### Klasör listeleme (Java SDK) — Java bulma sırası
`BOE_JAVA_EXE` → BOE gömülü SAP JVM (`<BOE>\win64_x64\sapjvm\bin\java.exe`) →
`JAVA_HOME` → `PATH`. BOE SDK: `java\lib\cesession.jar` (veya `BOE_JAVA_LIB`).

> **⚠ Java sürümü:** SAP JVM **Java 8**'dir; `CmsDownloader.java` `--release 8`
> ile derlenir (`build.ps1` otomatik). SDK/JVM yoksa `build.ps1` bu adımı atlar,
> uygulamanın geri kalanı çalışır.

## Ortam göçü — klasör başına LCMBIAR ("Göç paketleri")

Bir BO ortamındaki içeriği **başka bir ortama taşımak** için. Tek dev bir
LCMBIAR hem riskli (bir hata bütün paketi çöpe atar) hem de nerede kalındığını
göstermez; onun yerine **içinde doğrudan nesne olan her klasör için ayrı bir
paket** üretilir. Paketleri hedefte tek tek promote edersiniz, böylece göç
adım adım ve geri alınabilir şekilde ilerler. **Yüklemeyi de araç yapar** —
bkz. [Geri yükleme](#geri-yükleme--paketleri-hedef-sisteme-uygulama).

Yukarıdaki "CMS'ten İndir"den farkı: o, raporları **analiz etmek** için indirir
(bağımlılıklar kapalı, küçük dosyalar). Bu ise **taşımak** için paketler —
universe, bağlantı, yetki, grup, erişim seviyesi ve zamanlamalar dahil.

### Nasıl çalıştırılır

Arayüzde: **CMS sihirbazı → 3. adım → "Göç paketleri — her klasör için ayrı
LCMBIAR" → İndir**.

Uzun bir göç için konsol daha uygundur (oturum kapanmaz, çıktı dosyaya gider):

```bat
BI-Inspector.exe cms-goc --cms SUNUCU:6400 --kullanici Administrator ^
    --cikti D:\goc --kok "Public Folders"
```

Parolayı komut satırına **yazmayın** — boş bırakılırsa gizlice sorulur
(`CMS_PAROLA` ortam değişkeni de okunur). Kesilirse **aynı komut** kaldığı
yerden devam eder.

### Önce bak, sonra başlat

**Klasör / nesne analizi** düğmesi CMS'i tarar ve planı gösterir — hiçbir şey
indirmez. Planda her satır tek tek işaretlenebilir; «Sistem» ve «Kişisel»
rozetli satırlar tek düğmeyle elenir. Konsolda karşılığı `--yalniz-plan`,
eleme için `--haric "yol1,yol2"` ve `--kisiselsiz`.

> **`~WebIntelligence` nedir?** Her kullanıcının kişisel (Favorites) klasörü
> içindeki gizli klasör; Web Intelligence belge düzenlenirken oraya
> taslak/kurtarma kopyaları yazar. Hedefe taşımanın faydası yoktur. İçinde
> gerçek rapor sayıldığı için plandan kendiliğinden düşmez ("hiçbir rapor
> kaçmasın" kuralı önce gelir) — **Kişisel klasörleri çıkar** ile elenir.
> Ayrıntı: [docs/CMS-GOC.md](docs/CMS-GOC.md).

### Yerele indirmeden doğrudan hedef CMS'e

Yöntem listesinin **dördüncü seçeneği**: *"Doğrudan göç — kaynaktan hedef
CMS'e taşı (dosya üretilmez)"*. LCMBIAR üretilmez; `lcm_cli` nesneleri
kaynaktan okuyup doğrudan hedefe yazar. Hedef sunucu alanları seçeneğin
hemen altındadır, ana düğme **"Taşı"** olur.

Paketler **parça parça** gider: her paket bittiğinde kaydedilir, iş
kesilirse aynı düğmeyle kaldığı paketten devam eder, `00_iskelet` önce gider
ve düşerse kalanlara başlanmaz. Konsolda:

```bat
BI-Inspector.exe cms-goc --cms KAYNAK:6400 --kullanici Administrator ^
    --cikti D:\goc-kaydi --hedef-cms HEDEF:6400 --hedef-kullanici Administrator
```

`--cikti` burada yalnız **kayıt** klasörüdür; paket yazılmaz. Karşılığında
elinizde yeniden kullanılabilir bir paket kalmaz ve iş yarıda kalırsa hedefe
kısmen yazılmış olur — ikisi de bilinçli bir değiş tokuştur.

> ⚠ `lcm_cli.bat` bir **sunucu** bileşenidir, Client Tools ile gelmez.
> Bu yüzden göç **kaynak BO sunucusunun üzerinde** çalıştırılır.

### Tam göçten sonra: yalnız değişenleri taşı

Tam göç bittikten sonra, canlıya geçişe kadar kaynakta çalışma sürer. İki
göç yönteminde de *«Yalnız şu tarihten sonra değişenleri taşı»* kutusu,
kaynakta o tarihten sonra **oluşturulan ya da değişen** raporları,
zamanlamaları, klasörleri (içerik, ad, yer, yetki) ve universe'leri bulur;
taşımadan önce adlarıyla gösterir ve yalnız onları gönderir.

- İlk koşuda tarihe tam göçün başladığı anı yazın. Sonraki koşularda tarih
  kendiliğinden önerilir (bir önceki başarılı koşunun başlangıcından bir
  saat geri).
- Kayıtlar, kayıt klasörünün altında ayrı bir `fark-…` klasörüne yazılır;
  tam göçün kayıtlarına dokunulmaz. `FARK-DEGISENLER.md` değişenlerin tam
  listesidir.
- Değişen **bağlantılar taşınmaz**, yalnız bildirilir. Hedefte bağlantıları
  değiştirdiyseniz «Bağımlılıklar» kutusunu kapatın; açıkken taşınan her
  rapor bağlantısını da hedefte üzerine yazar.
- Kaynakta **silinen** nesne hedeften silinmez; kaynağın Geri Dönüşüm
  Kutusu'ndakiler «kaynakta silinen» diye listelenir, hedefte elle silinir.

```bat
BI-Inspector.exe cms-goc --cms KAYNAK:6400 --kullanici Administrator ^
    --cikti D:\goc-kaydi --hedef-cms HEDEF:6400 --hedef-kullanici Administrator ^
    --bagimliliksiz --degisenler "17.12.2026 16:00"
```

Sonraki koşularda `--degisenler son`. Ayrıntı ve ölçümler:
[docs/CMS-GOC.md](docs/CMS-GOC.md).

### Paketlerin içinde ne var

Universe'ler, bağlantılar, nesne ve uygulama düzeyi yetkiler, kullanıcı
grupları, erişim seviyeleri, rapor yorumları ve **yinelenen zamanlamalar**.
Üretilen bir paketin iç indeksi açılıp doğrulandı: 10 WebI raporu, 4 klasör,
2 kullanıcı grubu, `Full Control` erişim seviyesi, 142 `io:Rights` bloğu,
78 tekil yetki, 32 Denied.

### Import sırası

`00_iskelet.lcmbiar` hedefte **önce** gider: klasör ağacını, grupları, erişim
seviyelerini ve üst düzey yetkileri o kurar. İçerik paketleri ancak ondan
sonra doğru yere ve doğru miras zincirine iner. Çalışma bitince
`GOC-RAPORU.md` yazılır — ne üretildi, ne hata aldı (sebebiyle), ne yarıda
kaldı, ve import sırası tablosu.

### Geri yükleme — paketleri hedef sisteme uygulama

Arayüzde: **CMS'e Geri Yükle** sayfası. Hedef sistemi girer, paket klasörünü
seçer, **Tara**'ya basarsınız; tablo yükleme sırasını gösterir. **Yükle**
onay sorar (kaç paket, hangi sisteme), sonra sırayla uygular. **Durdur**
çalışan paketi keser; aynı iş sonra kaldığı yerden devam eder.

Konsolda:

```bat
BI-Inspector.exe cms-geri --cms HEDEF:6400 --kullanici Administrator ^
    --paketler D:\goc
```

**İskelet paketi hata alırsa kalan paketlere başlanmaz.** Klasörler
kurulmadan içerik yüklenirse LCM klasörleri içerikten türetir; hedefte aynı
adla elle açılmış bir klasör varsa ağaç ikiye bölünür.

Canlıda doğrulandı: `IQ Lab` klasörü hedefte `Mapped(IQ Lab)` ile **CUID
üzerinden eşleşti, kopyası oluşmadı**, ve raporun **yinelenen zamanlaması da
geri geldi** (`Scheduled Sub-instance`). Ayrıntı:
[docs/CMS-GOC.md](docs/CMS-GOC.md).

### Bilinmesi gerekenler (hepsi canlı sistemde ölçüldü)

- **`SI_PARENT_ID` çalışmıyor** — dolu bir klasörde bile 0 nesne döner, hata da
  vermez. **`Selected_CUIDS` sessizce yok sayılır.** Doğru biçim
  `SI_ID IN (...)`.
- **"En alt klasör" kuralı yanlıştır.** Hem alt klasörü hem doğrudan raporu
  olan klasörler vardır; yalnız yapraklar paketlenirse o raporlar hiç taşınmaz.
- **Sistem klasörleri atlanır** (`LCM/Promotion Jobs`, `Inboxes`, `Probes`…),
  ama **içinde gerçek rapor olan klasör atlanmaz** — bu kural bir sistem
  klasöründe bulunan 5 gerçek WebI raporu yüzünden kondu.
- **Promotion job'ları CMS'te birikir.** Zaman zaman CMC → `LCM/Promotion Jobs`
  altındaki eski `GOC_*` işleri silinebilir (ölçüldü: 38 job = 134 MB).
- **`lcm_cli` iş bitince LCMBIAR parolası sorar** ve cevapsız kalırsa süresiz
  bekler (ölçüldü: 4,5 saat). Araç bunu kendisi hallediyor.

Ayrıntı, ölçüm tabloları ve tuzakların tamamı:
**[docs/CMS-GOC.md](docs/CMS-GOC.md)**

## Bu depo hakkında

Bu depo, uygulamanın **paylaşım için yayımlanan** sürümüdür. Geliştirme ayrı
bir depoda sürer; belirli aşamalarda temizlenmiş sürüm buraya aktarılır. Bu
yüzden burada commit geçmişi kısadır.

Testler (300'den fazla birim testi ve regresyon testleri) geliştirme deposunda
durur: gerçek ortamlardan alınmış örnek dosyalara dayandıkları için burada
yayımlanmazlar.

Kod içindeki *"Ölçüldü (saha, …)"* notları, bir kuralın tahmine değil gerçek
bir kurulumda yapılan ölçüme dayandığını gösterir; kurum ve sunucu adları
çıkarılmıştır.

## Lisans

© 2026 Oguzhan Balaban. Tüm hakları saklıdır; bu depoya bir açık kaynak
lisansı eklenmemiştir. Kullanım ya da katkı için yukarıdaki iletişim
bilgilerinden ulaşın.

SAP, BusinessObjects ve Web Intelligence, SAP SE'nin tescilli markalarıdır.
Bu proje SAP ile bağlantılı değildir ve SAP'ye ait hiçbir kütüphaneyi
içermez; CMS özellikleri, sizin kurulumunuzdaki SAP istemci araçlarını
kullanır.

## Yol haritası / geliştirme notları

Uygulama modüler; parça parça özellik eklenip çıkarılabilir. Olası eklemeler:

- Nesnelerin rapor bloklarında/tablolarında fiilen kullanılıp kullanılmadığı
- Değişkenler (variables) ve formüller listesi (`DocumentVariable` akışı)
- Nesne bazında raporlar-arası çapraz referans ("nerede kullanılıyor")
- Universe .unx dosyasıyla eşleştirip klasör/sınıf bilgisini zenginleştirme
