# Ortam göçü: klasör başına LCMBIAR

Bir BO ortamındaki içeriği (raporlar, universe'ler, bağlantılar, yetkiler,
gruplar, zamanlamalar) başka bir ortama **parça parça** taşımak için.

Tek dev bir LCMBIAR üretmek iki sebepten kötüdür: bir hata tüm paketi çöpe
atar ve nerede durduğun belli olmaz. Bu yöntem onun yerine klasör başına bir
paket üretir; her paketi hedefe tek tek promote edersin, hangisinin gittiği ve
hangisinin kaldığı yazılı olarak durur.

## Nasıl çalıştırılır

**Arayüzden:** CMS sihirbazı → 3. adım → yöntem olarak *"Göç paketleri — her
klasör için ayrı LCMBIAR"* → **İndir**. Klasör seçmezsen tüm CMS taranır.

**Konsoldan** (uzun göçlerde daha iyi — oturum kapanmaz, çıktı dosyaya gider):

```
BI-Inspector.exe cms-goc --cms SUNUCU:6400 --kullanici Administrator ^
    --cikti D:\goc --parca 200
```

Parolayı komut satırına **yazma**: boş bırakılırsa gizlice sorulur, ya da
`CMS_PAROLA` ortam değişkeninden okunur. Komut satırına yazılan parola işlem
listesinde ve kabuk geçmişinde görünür.

Kesilirse **aynı komutu tekrar çalıştır**: üretilmiş paketler atlanır, yalnız
kalanlar denenir.

## Nerede çalıştırılmalı

`lcm_cli.bat` bir **sunucu** bileşenidir; Client Tools ile gelmez. Yani bu
yöntem **kaynak BO sunucusunun üzerinde** çalıştırılır. Java yardımcısı Java 8
hedefiyle derlenir (`build.ps1` bunu `--release 8` ile sağlar); BO 4.x
sunucularındaki gömülü SAP JVM Java 8'dir, daha yenisiyle derlenirse orada
`UnsupportedClassVersionError` verir.

## Paketlerin sırası

Paketler import sırasına göre numaralanır:

| Dosya | İçerik |
|---|---|
| `00_iskelet.lcmbiar` | Tüm klasör ağacı (boş), kullanıcı grupları, erişim seviyeleri, üst düzey yetkiler |
| `01_…` `02_…` | İçerik paketleri — üstten alta, önce ebeveyn klasör |

**İskelet paketi hedefte ÖNCE import edilmeli.** Yetkiler genelde üst klasörde
tanımlanıp aşağı miras alınır; gruplar ve erişim seviyeleri hedefte yoksa
yetkiler bağlanacak kimse bulamaz. İçerik paketleri ancak iskeletten sonra
doğru yere ve doğru miras zincirine iner.

Çalışma bitince `GOC-RAPORU.md` yazılır: ne üretildi, ne hata aldı (sebebiyle),
ne yarıda kaldı, ve import sırası tablosu. `_durum.json` devam bilgisini tutar.

## Paketin içinde ne var

15.12.2026'da laboratuvarda üretilen bir paketin iç indeksi ölçüldü:

| İçerik | Adet |
|---|---|
| Webi raporu (klasördeki 10 raporun tamamı) | 10 |
| Klasör nesnesi (yapı yeniden kurulsun diye) | 4 |
| Kullanıcı grubu | 2 |
| Erişim seviyesi (`Full Control`) | var |
| `io:Rights` / `io:Principal` / `io:PrincipalCUID` blokları | 142 |
| Tek tek yetki tanımı | 78 |
| Reddedilmiş (Denied) yetki | 32 |

Bunu sağlayan bayraklar: `exportDependencies`, `includeSecurity`,
`includeApplicationSecurity`, `includeTopLevelSecurity`, `includeComments`,
`selectUser=all`, `selectGroup=all`.

### `Parent Id referenced does not exist` — iskeletin ebeveyn kuralı (v2.2.0)

**Ölçüldü (saha, 17.12.2026, 1167 nesnelik gerçek iş).** İskelet işi
`Partial Success` döndü: 1159 nesne taşındı, 8 klasör düştü ve uygulama
kalan **49 paketin tamamını iptal etti**. Düşen 8'in dökümü:

| Nesne | Sebep |
|---|---|
| `~WebIntelligence` ×5 | `Parent Id referenced does not exist.` |
| bir kullanıcının kişisel klasörü | `Parent Id referenced does not exist.` |
| `Report Samples` | `another object with the same name and type already exists under object 'Root Folder'. (FWB 00026)` |
| `Feature Samples` | `Parent Id referenced does not exist.` (üstteki satırın çocuğu) |

İki ayrı kök neden vardı:

**1. İskelet sorgusu ebeveyni almıyordu.** Kök klasör verilmediğinde sorgu
`SELECT * FROM CI_INFOOBJECTS WHERE SI_KIND='Folder' AND SI_INSTANCE=0`
oluyordu. Kullanıcının kişisel klasörünün `SI_KIND`'i **`Folder` değil,
`FavoritesFolder`**. Sorgu çocuğu alıyor, ebeveyni almıyordu. Pakette tek
bir `FavoritesFolder` satırı yoktu — sayıldı, sıfır. Aynı sorgu kullanıcının
elediği sistem klasörlerini de (LCM, Monitoring, Inboxes…) yine de promote
ediyordu; ekranda "1328 nesne" yazarken işe 1167 nesne gidiyordu.

Artık iskelet **plandaki klasörlerin ID'siyle** kuruluyor ve
`agac_kapanisi()` kuralı uygulanıyor: **eleme yüzünden dışarıda kalan bir
klasörün altı da pakete girmez.** Kapsam dışı kalanlar (kullanıcı bir kök
klasör seçtiyse onun üstündekiler) bu kurala girmez — onlar hedefte zaten
durur, kapsamın tepesi düşmemelidir.

İskelete alınamayan bir klasörün **içerik paketi de üretilmez** (v2.2.1):
hedefte yeri olmadığı için zaten hata verirdi. Sessizce düşmez — atlananlar
listesinde adıyla, sebebiyle ve kaç rapor etkilendiğiyle (`Webi×5`) durur.

**2. Taşınamayan bir klasör bütün göçü durduruyordu.** Doğru kural:
**bir klasör düştüyse yalnız o klasörün altındaki paketler etkilenir.**
`klasor_engel_degil()` bunu uyguluyor; düşen bir *rapor* ya da *universe*
ise karar değişmez — o gerçek eksiktir ve göç durur.

Altındaki paketler `atlandi` işaretlenir, hiç denenmez (zaten
`Parent Id ... does not exist` verirlerdi) ve **raporda ayrı bir başlıkta,
adlarıyla ve sebebiyle** listelenir. Mesajda da sayılır:
"… , 2 paket atlandı (üst klasörü taşınamadı)".

`Report Samples` için ayrıca: hedefteki BI 2025 kurulumu kendi örnek
klasörünü yaratmış, CUID'i farklı. `zaten_var` bayrağı bunu tanır ve işi
durdurmaz — klasör hedefte DURUYOR. Ama altındaki içerik yine gidemez
(rapor kendi kaynak ebeveynini arar), bu yüzden o paketler atlanır.

### `lcm_cli -help` — ÖLÇÜLEN tam seçenek listesi (17.12.2026, laboratuvar)

Tahmin değil, aracın kendi çıktısı. Uzun süre **iki seçeneği kullanmıyorduk**
ve ikisi de sahadaki hataların doğrudan karşılığıydı:

| Seçenek | Değer | Ne işe yarar |
|---|---|---|
| `limitQueryBatchSize` | true/false | **false = 1000 nesne tavanı kalkar.** Yazılmazsa lcm_cli sorguyu 1000'de keser |
| `forceOverride` | true/false | Hedefte **aynı adla farklı CUID'li** nesne varsa ezer (`Override` tek başına yetmez) |
| `Override` | true/false | CUID eşleşen nesneyi ezer |
| `renameObjects` | true/false | Çakışmada yeniden adlandırır ("Rapor (1)") — kapalı tutuyoruz |
| `timeout` | saniye | İş zaman aşımı |
| `Selected_CUIDS` | CUID listesi | Sorgu yerine doğrudan CUID ile seçim |
| `batchJobQuery` | sorgu | Toplu iş sorgusu |

Tam liste: `LCM_CMS/userName/password/authentication`, aynısı
`Destination_*` ve `Source_*` için, `action`, `importLocation`,
`exportLocation`, `Selected_CUIDS`, `includeSecurity`, `includeComments`,
`includeApplicationSecurity`, `includeTopLevelSecurity`,
`includeFederationJobsRelationship`, `overwriteUserGroupBIPreference`,
`exportDependencies`, `exportQuery`, `exportQueriesTotal`,
`limitQueryBatchSize`, `lcmbiarpassword`, `JOB_CUID`, `lcmproperty`,
`consolelog`, `resultFileName`, `logFileName`, `Override`, `forceOverride`,
`renameObjects`, `timeout`, `jobName`, `*_systemID`, `*_clientID`,
`batchJobQuery`, `selectUser`, `selectGroup`.

### 1000 NESNE TAVANI — sessiz veri kaybı (v2.4.0'da kapatıldı)

**Ölçüldü (saha, 17.12.2026 10:22).** lcm_cli log'una şunu yazdı:

```
Query 1 returned 1.265 objects, but only the first 1.000 will be added to
the promotion job. To add all objects turn off limit query batch size
option or use TOP clause in query.
```

**265 klasör işe hiç girmedi.** Sonuç dosyasında satırları bile yok. İş
`Success` döndü, paket başarılı sayıldı, rapora "taşındı" yazıldı. Gerçek bir
göçte bu, raporların bir kısmının hedefte hiç oluşmaması ve kimsenin fark
etmemesi demektir.

İki katmanlı çare: `limitQueryBatchSize=false` tavanı kaldırır, ayrıca
`kirpilma_var_mi()` uyarı satırını okur ve bayrak onurlandırılmazsa paketi
**kısmi** sayıp kaç nesnenin düştüğünü yazar.

### AD ÇAKIŞMASI — `Override` yetmez (v2.4.0'da kapatıldı)

**Ölçüldü (saha, 17.12.2026 10:22).** `Override=true` olmasına rağmen:

```
Report Samples | Folder | 6091 | Copied | Commit attempted and failed.
Failure : Could not commit object 'Report Samples' because another object
with the same name and type already exists under object 'Root Folder'.
(FWB 00026) ... Trying to create an object with duplicate name. Id = 14030
```

`Override` **CUID ile** eşleştirir. Hedefteki `Report Samples` BO'nun kendi
kurulumuyla gelir ve CUID'si kaynaktakinden farklıdır — eşleşmez, yeni nesne
sayılır, ada çarpar. `forceOverride=true` bu durumda ezer.

### YALNIZ KLASÖRLER VE YETKİLER (v2.4.0)

Kullanıcının tarifi: *"önce klasör ve klasörlerdeki yetkiler ile ama tamamen
içeriksiz olarak göndermek istiyorum, sonra içerikleri göndeririz ki bu
sayede parent not exist hatası da almayız."*

| Ne gider | Ne gitmez |
|---|---|
| Klasörler (boş ara klasörler dâhil) | Rapor, universe, bağlantı |
| Klasörlerin üzerindeki yetkiler | Zamanlanmış örnekler |
| O yetkide adı geçen kullanıcı/gruplar | Yorumlar |

- `exportDependencies=false` **zorlanır** (`pkg.kind == "klasor_yalniz"`).
  Zorlanmazsa kullanıcı "bağımlılıklar" kutusunu açık bıraktığında universe
  ve bağlantı id'leri sorguda olmasa bile gelir.
- Boş ara klasörler **şart**: girmezlerse ağaçta delik kalır ve altındaki
  klasör hedefte `Parent Id referenced does not exist` alır.
- Klasörler ebeveyn-önce (derinlik, sonra yol) sıralı, 1000'lik gruplara
  bölünür. Ata önceki grupta kalır.
- Ayrı iskelet paketi üretilmez; bu kipin paketleri iskeletin ta kendisidir.

**Uyarı:** `selectUser=all` + `Override=true` hedefteki hesapları **ezer**.
10:22'de Administrator, Administrators ve Everyone dâhil 126 kimlik nesnesi
böyle yazıldı. Hesaplar hedefte zaten varsa `none` yeter.

### GERİ DÖNÜŞÜM KUTUSU — 545 hatanın kök sebebi 3 nesneydi (v2.5.0)

**Ölçüldü (saha, 17.12.2026 16:15).** İki işte 188 + 357 klasör düştü,
hedefte tek klasör oluşmadı. Satırların 542'si zincirlemeydi:

| Mesaj | Anlamı |
|---|---|
| `Parent Id referenced does not exist.` | üst klasör hedefte yok |
| `Parent Id references missing object` | aynısı |
| `Object not found (15968) ... Parent Id references missing object` | babası aynı işte 15968 numarasını aldı ama geri alındı |
| `The property list(s) 'SI_PARENTID' committed on the object ...` | aynısı |

Gerçek sebep 3 satırdaydı:

| Mesaj | Anlamı |
|---|---|
| `The object you are trying to promote may be available in the Recycle Bin. Delete the object from the Recycle Bin and try again.` | nesne hedefin Geri Dönüşüm Kutusu'nda |
| `The property SI_GUID of info object with id number N is not unique. Table = 'dbo.CMS_InfoObjects7'. Column = 'SI_GUID'.` | aynı durumun veritabanı yüzü |

Silinen nesne kutuda GUID'ini korur; CUID eşlemesine girmez (o yüzden
`Mapped` değil `Copied` görünür) ama yeniden yazılmak istenince çakışır.
**Çözüm hedef CMC → Recycle Bin'i boşaltmaktır.** Araç bunu yapmaz (müşteri
sisteminde kalıcı silme), yalnız söyler.

**Çürütülen yorum:** "lcm_cli iş içinde sırayı bozuyor." Hayır — `saha`
hedefte 15968 numarasını aldı ve 12 çocuğu `Object not found (15968)` dedi;
yani baba ÖNCE denenmişti. Ayrıca lcm_cli sorguda olmayan ataları işe
kendiliğinden ekliyor (`saha` ikinci işin sorgusunda yoktu, sonucunda var).

Yine de yalnız-klasör işleri artık **seviye seviye** gider (bir işte tek
derinlik) ve bir seviye yazılamazsa alt seviyeler gönderilmez: sıra işler
arasında garanti edilir, hata da ilk işte görülür.

**`Commit is not required` ≠ kuruldu.** O satır "hedefte zaten vardı"
demektir. Klasörün oluştuğu yalnız `Copied` + `Commit is successful`
satırından anlaşılır; araç her işte bu sayımı yazar.

### Yeniden başlatma ve KISMİ işler (v2.5.1)

Durum `_durum.json` dosyasında, iş başına döküm `_loglar_dogrudan\NN.result`
dosyasında durur. Yeniden başlatmada:

| Önceki durum | Ne olur |
|---|---|
| tamam | atlanır |
| kısmi, gitmeyenlerin hepsi kullanıcı/grup ya da "hedefte aynı adla var" | atlanır (karar sonuç dosyasından verilir) |
| kısmi, bir klasör düşmüş | yeniden gönderilir |
| kısmi, sonuç dosyası yok | yeniden gönderilir |
| hata / iptal / bekliyor | yeniden gönderilir |

**Ölçüldü (saha, 17-18.12.2026):** 223 işin 173'ü yalnız `FWB 00026`
kullanıcı çakışması yüzünden KISMİ bitti (kaynakta çoklanmış hesaplar;
her işte aynı 2-5 kullanıcı). `forceOverride` bu koşuda kullanıcı ad
çakışmasını çözmemiş görünüyor; ancak koşudaki "üzerine yaz" kutusunun
durumu doğrulanmadı, kesin değil.

### Paket türü karşılaştırması TEK KAYNAKTAN (v2.4.1)

`cms_migrate.ICERIK_TURLERI = ("klasor", "koksuz", "klasor_yalniz")`.

v2.4.0'da `klasor_yalniz` türü eklendi ama "bu paket gönderilecek mi?"
kararı **14 ayrı yere** `kind == "klasor"` diye dağılmıştı. Sonuç: kutu
işaretlenip göç başlatılınca arayüz "Paketlenecek içerik bulunamadı." deyip
durdu. Birim testlerinin hepsi geçiyordu — hiçbiri o kapıdan geçmiyordu.

**Yeni tür eklerken bu listeye de ekleyin.** Ayrıca `qt_ui_tests.py`
içindeki `test_qt_yalniz_klasorler_arayuzden_calisiyor` artık
`JobWorker._migrate()`'i gerçekten çağırıyor ve plan penceresine giden
paketleri doğruluyor; planlayıcıyı tek başına sınamak yetmiyor.

### İskelet yalnız SEÇİLEN klasör ailesini kapsar (v2.3.0)

**Ölçüldü (saha, 17.12.2026 11:48).** Kullanıcı yalnız `saha/Arge
klasörü`yı seçmişken iskelete **746 klasör** girdi. Sebep koddaydı:
`only_paths` iskelet bloğundan *sonra* hesaplanıyordu, dolayısıyla seçim
yalnız içerik paketlerine uygulanıyordu. Kullanıcının hiç seçmediği
`~WebIntelligence` ve kişisel klasörler işin içinde görünüyordu.

Artık **"İskelete yalnız seçtiğim klasör ailesini koy"** (varsayılan açık,
konsolda `--tum-agac` ile kapatılır): iskelet = seçilenler + altları +
**ataları**. Ata şart: hedefte `saha` yoksa altındaki klasör
`Parent Id referenced does not exist` verir.

### `includeApplicationSecurity` varsayılan KAPALI (v2.3.0)

**Ölçüldü (saha, 17.12.2026 10:22 koşusunun sonuç dosyası).** Açıkken
hedefteki **29 uygulama nesnesinin** yetkisi kaynaktan yazıldı:

```
Promotion Management | LCM | 4660 | Overwritten | Committed security only
CMC | CMC | 607 | Overwritten | Committed security only
BI launch pad | InfoView | 609 | Overwritten | Committed security only
...
```

`LCM` ve `Promotion Jobs` **klasörlerine** dokunulmadı
(`Commit is not required`), ama uygulama yetkileri değişti. Bir klasör
göçünün isteyeceği şey değildir: sistem geneli bir ayardır ve hedefte
Promotion Management'ı kullanılamaz hâle getirebilir. `includeTopLevelSecurity`
de aynı gerekçeyle kapalı. İsteyen onay kutusundan açar.

### lcm_cli'nin null hataları

İki ayrı null hatası ölçüldü, ikisi de `Promotion Management ended with
error` ile biter ve **hata kodu/metni vermez**, çıplak bir Java satırı basar:

| Satır | Ne demek |
|---|---|
| `IInfoObject.getID() … 'promotionJobsObject'` | **SEBEP BİLİNMİYOR.** Ölçülen tek şey çökme noktası: lcm_cli Central CMS'e giriyor, `Selecting promote action.` yazıyor ve Source CMS girişine HİÇ gelmeden ölüyor — yani sorgu CMS'e hiç gönderilmiyor, sorgunun içeriği/uzunluğu/paketleme ile İLGİSİ YOK (saha 17.12 11:49, 13:22) |
| `IJob.getCUID() … 'scheduledJob' is null` | Sorgu **hiçbir nesneyle eşleşmedi** (laboratuvarda üretildi) |

**Sınanan ve çürütülen hipotez:** uzun sorgu. laboratuvarda 5645 karakterlik
tek satırlık `SI_ID IN (...)` sorgusu sorunsuz çalıştı (çıkış kodu 0); aynı
ID'ler 6 sorguya bölündüğünde de çalıştı. Uzunluk sebep değil.

**Bayat kayıt tuzağı:** lcm_cli erken ölürse `.result` dosyasını hiç
yazmaz. Önceki koşunun dosyası orada durduğu için teşhis o koşunun
nesnelerini gösteriyordu. Artık her paket başlamadan `.log`, `.result` ve
`.stdout.txt` siliniyor.

### Her bayrak AYRI seçilir (v2.1.0, 17.12.2026)

Bu bayraklar eskiden **tek parça bir demetti**: ya hepsi açıktı ya hiçbiri.
Kullanıcının itirazı haklıydı — gereksiz olanı istemeyince gerekli olan da
eleniyordu. Artık her biri kendi onay kutusu / açılır listesi
(`parser/lcm_options.py` → `ContentOptions`):

| Seçenek | lcm_cli bayrağı | Varsayılan |
|---|---|---|
| Bağımlılıklar (universe, bağlantı, zamanlanmış örnekler) | `exportDependencies` | açık |
| Nesne düzeyi yetkiler | `includeSecurity` | açık |
| Uygulama yetkileri (CMC, BI launch pad) | `includeApplicationSecurity` | açık |
| Üst düzey (kök) yetkiler | `includeTopLevelSecurity` | açık |
| Rapor yorumları | `includeComments` | açık |
| Kullanıcılar | `selectUser` | `all` |
| Kullanıcı grupları | `selectGroup` | `all` |
| Data federation iş ilişkileri | `includeFederationJobsRelationship` | kapalı |
| Grup BI tercihlerinin üzerine yaz | `overwriteUserGroupBIPreference` | kapalı |

**Değerler sunucuya soruldu, ezberden yazılmadı** (17.12.2026, laboratuvar,
`lcm_cli.bat -help`)::

    -selectUser    all or none or excludeTP or onlyTP
    -selectGroup   all or none or excludeTP or onlyTP

`TP` = *third party*, yani AD / LDAP / SAP'tan gelen kimlikler.
**`excludeTP`, sahadaki `Partial Success` sorununun doğrudan karşılığıdır:**
hedefte AD kimliği kurulu değilken `all` ile giden AD grupları taşınamıyor
ve iş kısmen başarılı bitiyordu.

İki kural korunuyor:

* **İskelet pakette bağımlılık her zaman kapalıdır** (amaç yapı + yetki,
  içerik değil); kullanıcının öteki seçimleri iskelette de geçerlidir.
* **Geri yüklemede `exportDependencies` / `selectUser` / `selectGroup`
  gösterilmez.** Onlar pakete neyin KONDUĞUNU belirler; geri yüklemede
  paketin içinde ne varsa odur. Gösterilselerdi hiçbir şey yapmayan üç
  denetim olurdu.

Konsolda: `--bagimliliksiz`, `--yetkisiz`, `--uygulama-yetkisiz`,
`--ust-duzey-yetkisiz`, `--yorumsuz`, `--kullanicilar <kip>`,
`--gruplar <kip>`, `--federation-iliskileri`, `--grup-bi-tercihi`.
Seçilenler iş kaydına ve rapora tek satır olarak yazılır.

**Promotion Manager ile indirmede de aynı seçenekler var.** Eskiden o yolda
yalnız `exportDependencies` vardı; indirilen pakete yetki, grup ve yorum
koymanın yolu yoktu. Seçenek verilmezse o yol bire bir eskisi gibi çalışır
(yazılmayan bayraklar için lcm_cli'nin varsayılanı **ölçülmedi**, bu yüzden
açıkça `false` yazılmıyor).

Üretilen LCMBIAR **iç içe zip**tir: dış arşiv promotion job'ıdır, gerçek
içerik `<jobCUID>.005` içindeki iç arşivdedir. `biar.py` bunu zaten çözer, yani
üretilen paketleri uygulamanın kendisiyle açıp doğrulayabilirsin.

## Taşınmayan sistem klasörleri

Bazı klasörler **varsayılan olarak atlanır**: hedef sistem onları kendisi
kurar, kullanıcıya özeldir ya da taşınması zararlıdır. Atlananlar her
çalışmada `GOC-RAPORU.md`'ye gerekçesiyle yazılır. Kapatmak için arayüzde
*"Sistem klasörlerini de paketle"*, konsolda `--sistemi-de-al`.

En önemlisi ölçülerek bulundu: **`LCM/Promotion Jobs` 16 "nesne" için 134 MB.**
Promotion job'ların her biri kendi dışa aktarım yükünü *içinde* taşır; yani o
klasörü paketlemek geçmiş tüm göç paketlerini yeniden paketlemek demektir.
Laboratuvarda toplam 157,9 MB'lık çıktının 134,2 MB'ı tek bu klasördendi.

**İçerik her zaman kazanır.** Bir klasörde kullanıcının ürettiği bir nesne
(Webi, Crystal, universe, bağlantı, publication...) varsa, o klasör atlama
listesinde olsa bile **atlanmaz**. Laboratuvarda bu tam bir yerde fark
yarattı: `~WebIntelligence` bir sistem klasörüdür ama içinde **5 gerçek
`Webi` raporu** çıktı. Liste körü körüne uygulansaydı o 5 rapor sessizce
göçün dışında kalırdı. Rapordaki tür dökümü sütunu atlanan her klasörde tam
olarak neyin düştüğünü gösterir, ki bunu kendin doğrulayabilesin.

Atlananlar: `LCM`, `Monitoring`, `Probes`, `Temporary Storage`,
`Internal Storage Folder`, `Inboxes`, `User Folders`, `Personal Categories`,
`~WebIntelligence`, `Platform Search Scheduling`, `Notification Schedule`,
`System Configuration Wizard`, `Visual Difference`, `Workflow Assistant`,
`Data Federation`, `GDPRObjects`, `Auditing`.

Buna ek olarak `--kok` ile tüm çalışma tek bir alt ağaca daraltılabilir
(örn. `--kok "Public Folders"`); hem içerik paketleri hem iskelet sorgusu
daralır. Gerçek bir göçte neredeyse her zaman gerekir.

## Hiçbir rapor kaçmaz — nasıl garanti ediliyor

Kural şu: **içinde doğrudan nesne olan her klasör paketlenir.** Rapor hangi
seviyede olursa olsun — en altta, ortada ya da kökün hemen altında — tam
olarak bir pakete girer. Yaprağa inip orada durmak değil, her seviyeyi
paketlemek esas; ara klasörlerin doğrudan raporları da böyle yakalanır.

**Köksüz nesneler.** Bir nesnenin ebeveyni her zaman bir klasör olmayabilir.
Ölçüldü: laboratuvarda tarama 162 nesne gördü, 39 klasör yayıldı, klasörlere
119 nesne atandı — aradaki fark hiçbir pakete girmiyor **ve hiçbir yerde
görünmüyordu**. Artık `tree` kipi bunları `TORPHAN` satırlarıyla tek tek
bildiriyor:

- içlerinde gerçek içerik varsa (Webi, Crystal, universe…) ayrı bir
  `koksuz.lcmbiar` paketine alınıyorlar;
- yoksa tür dökümleriyle rapora yazılıyorlar, paket üretilmiyor.

İkisi de olmadığında sessizce kaybolurlardı; bu yüzden sayısı sıfır olsa bile
rapor bu bölümü yazar.

Bu bir birim testiyle kilitli: dört seviyeli, her seviyesinde doğrudan
raporu olan bir ağaç parça parça bölünüp (parça boyutu 2) planlanıyor ve
üretilen tüm sorgulardaki ID'ler toplanıp ağaçtakilerle karşılaştırılıyor —
ne kayıp ne yineleme olmalı. Gerçek CMS verisiyle de doğrulandı: ağaçta
119 nesne, paketlerde 119 nesne, kayıp yok.

## Sorgu biçimi — neden `SI_ID IN (...)`

Hepsi 15.12.2026'da laboratuvarda (BI 2025 Patch 14) **ölçülerek** bulundu.
12 nesnesi olan bir klasörde:

| Sorgu | Sonuç |
|---|---|
| `SI_PARENT_ID=5434` | **0 nesne** — klasör doluyken bile; hata da vermiyor |
| `SI_PARENT_ID IN (5434)` | **0 nesne** |
| `SI_ANCESTOR IN (5434)` | 37 nesne — alt klasörleri de kapsıyor |
| `SI_ANCESTOR IN (5434)` + `Selected_CUIDS` | 37 nesne — **süzgeç sessizce yok sayıldı** |
| `SI_ID IN (5437,5441,…)` | **12 nesne — doğru** |

`Selected_CUIDS` tek başına verilince `lcm_cli` *"Job export queries are
missing."* deyip çıkıyor; `exportQuery` ile birlikte verilince yok sayılıyor
(dosya boyutu süzgeçsiz çalışmayla 1 bayt farklıydı). Yani daraltma için
kullanılamaz.

Bu yüzden klasörün doğrudan çocuklarının `SI_ID`'leri SDK ile okunur ve
sorguya tek tek yazılır. Klasör başına **tam ve tekrarsız** paketin tek yolu
budur.

### Neden "en alt klasör" yetmez

Hem alt klasörü **hem de** doğrudan raporu olan klasörler var. Laboratuvarda
`Web Intelligence Samples` böyleydi: 3 alt klasörü ve doğrudan içinde 12 WebI
raporu. Yalnız en alt klasörler paketlenseydi o 12 rapor **hiç taşınmazdı**.
Doğru kural "en alt klasör" değil, **"içinde doğrudan nesne olan her
klasör"**dür.

## Diğer ölçülen tuzaklar

1. **stdin'e iki boş satır yazılmazsa `lcm_cli` sonsuza kadar bekler.** İş
   bittikten sonra `Enter LCMBIAR Password:` sorar. Ölçüldü: 4,5 saat asılı
   kaldı, iş bitmiş olmasına rağmen dosya üretmedi. Boş satırlar şifresiz
   paket demektir — uygulamanın paketi okuyabilmesi için zaten istediğimiz bu.
2. **`exportQueriesTotal` olmadan sorgular hiç işlenmez.** İş hatasız biter
   (çıkış kodu 0) ama LCMBIAR üretilmez.
3. **Query Builder `<>` operatörünü reddeder** (`Not a valid query. FWB
   00025`). Tür dışlaması sorguda değil, kod tarafında yapılır.
4. **`SI_RECURRING` süzgeci çalışır.** `SI_INSTANCE=1 AND SI_RECURRING=1` → 0,
   `…=0` → 1 sonuç verdi; laboratuvarın gerçek durumuyla (tek yinelenmeyen
   zamanlama) birebir örtüştü. Bu yüzden ağaç taraması yalnız **yinelenen**
   zamanlamaları toplar — bir raporun yüzlerce çalışmış kopyası pakete girmez.
5. **Properties dosyası ISO-8859-1 okunur.** `exportLocation` içinde Türkçe
   karakter olursa dosya bozuk adla oluşur ve bulunamaz; bu yüzden çıktı dosya
   adları ASCII'ye indirgenir. Gerçek klasör adları paketin indeksinden
   okunduğu için bilgi kaybı olmaz.
6. **Parola properties dosyasında durmak zorundadır** — `lcm_cli` başka yoldan
   almıyor. Dosya çıktı klasörüne değil geçici bir yere yazılır ve
   kullanımdan hemen sonra silinir.

## İş adları benzersiz olmalı

Her export bir **promotion job** nesnesi yaratır ve bu nesne CMS'te
`LCM/Promotion Jobs` altında **kalıcı** olarak kalır. BO aynı ad + tür
ikilisine izin vermez. Sabit `GOC_01` adı kullanıldığında:

- ilk çalıştırma **başarılı**,
- ikinci çalıştırma — çıktı klasörü farklı olsa bile — **tamamen başarısız**.

Canlıda ölçülen hata:

```
The resources were not exported to the LCMBIAR file. (PRS 00029)
Could not commit object 'GOC_01' because another object with the same
name and type already exists under object 'Promotion Jobs'. (FWB 00026)
```

İki tuzak birden: `lcm_cli` loga önce iyimser biçimde
`Job "GOC_01" has been created.` yazar, gerçek hatayı **yalnız stdout'a**
verir. Log'a bakan biri "neden tam burada kesildi?" diye saatlerce arar —
sebep orada hiç yazmaz.

Araç artık iş adlarına çalıştırma kimliği ekliyor (`GOC_01_1215_231200`) ve
bu hata metnini tanıyıp çözümüyle raporluyor. Yine de job'lar birikir:
zaman zaman CMC → `LCM/Promotion Jobs` altındaki eski `GOC_*` işleri
silinebilir (ölçüldü: 38 job = 134 MB).

## Zamanlamalar pakete giriyor — ölçüldü

**Evet, giriyor.** 15.12.2026'da laboratuvarda baştan sona ölçüldü.

Laboratuvarda hiç yinelenen zamanlama yoktu, bu yüzden bir tane kuruldu: `IQ Lab`
klasöründeki tek rapora (`SI_ID 5936`) BOE Java SDK ile günlük yinelenen
zamanlama. CMS'te `SI_ID 6643`, `SI_RECURRING=1` olarak oluştu.

**1. Uygulama zamanlamayı buluyor.** Ağaç taraması: *"184 nesne, 1 yinelenen
zamanlama tarandı"*; `IQ Lab` paketi 2 nesne bekliyor (rapor + zamanlama).

Burada doğrulanan asıl şey şu: **bir zamanlamanın ebeveyni klasör değil,
raporun kendisidir.** Örnek 6643'ün ebeveyni 5936 (rapor), 5932 (klasör) değil.
Bu yüzden klasörün nesnelerini soran bir sorgu zamanlamayı ASLA getirmez;
ayrıca toplanıp sorguya eklenmesi gerekir. Kod bunu yapıyor.

**2. `lcm_cli` zamanlamayı işe alıyor.** Log:

```
| (1) SELECT * FROM CI_INFOOBJECTS WHERE SI_ID IN (5936,6643)
| Objects added as primary (total 2) in job "RAW_TEST_01"
|  - IQ GROUPO - Bölge Ürün Ciro (AWMK_sYFgM1Gs89eEAMQq10)   <- rapor
|  - IQ GROUPO - Bölge Ürün Ciro (AeT2p.vNm9xBntMIxJhFick)   <- zamanlama
| Objects excluded from primary (total 0)
```

**3. Zamanlama paketin İÇİNDE.** Üretilen 102.449 baytlık LCMBIAR'ın iç
indeksinde `wi:Webi` türünde **iki** nesne var ve zamanlanmış örneğin
`SchedulingInfo` bloğu kurduğum zamanlamanın birebir kendisini taşıyor:

| Alan | Pakette |
|------|---------|
| `BeginDate` | 2026-12-16 (kurulan: yarın) |
| `EndDate` | 2027-12-15 (kurulan: bir yıl) |
| `RightNow` | false |
| `Recurring`, `IntervalDays`, `NextRunTime`, `ScheduleStatus`, `ParentCUID` | var |

Pakette ayrıca bağımlılıklar da geldi: `dsl.unx:DSL.Universe=1`,
`ccis.dc:CCIS.DataConnection=1`, `ug:UserGroup=3`, `fo:Folder=6`.

### `--zamanlamasiz` zamanlamaları DIŞARIDA BIRAKMAZ

Aynı klasör arka arkaya iki kez paketlendi; tek fark, zamanlamanın ID'sinin
sorguya yazılıp yazılmaması:

| Çalıştırma | Sorgu | Paket | Zamanlama pakette? |
|-----------|-------|-------|--------------------|
| A (varsayılan) | `SI_ID IN (5936,6643)` | 102.465 bayt | **evet, bloğu dolu** |
| B (`--zamanlamasiz`) | `SI_ID IN (5936)` | 102.410 bayt | **evet, bloğu dolu** |

Sebep: `exportDependencies=true` raporun zamanlanmış örneklerini bağımlılık
olarak zaten getiriyor. Yani bayrak yalnızca ID'nin sorguya yazılıp
yazılmamasını belirler; zamanlamayı paketten çıkarmaz. Arayüzdeki onay kutusu
ve konsol yardımı bunu artık doğru söylüyor.

Zamanlamaları gerçekten dışarıda bırakmanın tek yolu `exportDependencies`'i
kapatmak olurdu — o da universe'leri ve bağlantıları da düşürürdü, yani göç
için kullanılamaz.

### Dikkat: "SchedulingInfo var" tek başına kanıt değildir

Her Webi raporu, hiç zamanlanmamış olsa bile **boş** bir `SchedulingInfo`
bloğu taşır. Zamanlaması hiç export edilmemiş bir pakette bile
`SchedulingInfo=20` ve `SI_SCHEDULE_TYPE=10` sayıldı. Kanıt, zamanlanmış
örneğin **kendi CUID'inin** pakette geçmesi ve bloğun dolu olmasıdır.


---

## Geri yükleme (hedef sisteme aktarma)

Paketleri hedef CMS'e basan taraf: arayüzde **CMS'e Geri Yükle** sayfası,
konsolda `cms-geri` komutu. İkisi de aynı modülü kullanır
(`parser/cms_restore.py`).

```
python -m webi_inspector.cli cms-geri \
    --cms HEDEF-BO:6400 --kullanici Administrator \
    --paketler C:\goc
```

Parola komut satırına yazılmaz: boş bırakılırsa gizlice sorulur
(`CMS_PAROLA` ortam değişkeni de okunur).

### lcm_cli anahtarları — sunucuya soruldu

Ezberden yazılmadı; 16.12.2026'da `lcm_cli.bat -help` çıktısından alındı:

| Anahtar | Ne işe yarar |
|---|---|
| `action=promote` | dışa aktarmanın tersi |
| `importLocation` | yüklenecek LCMBIAR'ın yolu |
| `Destination_CMS` / `_userName` / `_password` / `_authentication` | **hedef** sistem |
| `LCM_*` | işi yürüten merkezi CMS (tek sistemde hedefle aynı) |
| `Override` | hedefte aynı nesne varsa üzerine yaz |
| `renameObjects` | `false` — "Rapor (1)" istemiyoruz |
| `resultFileName` | nesne başına bir satır tutan CSV sonuç dosyası |

Aynı çıktıda **`-jobName` yalnız export sorgu işleri içindir** yazıyor;
dışa aktarmadaki "aynı adlı promotion job" (FWB 00026) tuzağı burada yok.

### Ölçülen tuzak: standart girdi

İlk denemede her paket **1 saniyede** şu hatayla düştü:

```
Promotion Management CLI started
Incorrect function
Promotion Management ended with error
```

Sebep: lcm_cli içe aktarmada LCMBIAR parolasını **standart girdiden**
okuyor (`Getting sensitive data from standard input`). `stdin` olarak `NUL`
verilince okuma hata veriyor. Boş satır içeren gerçek bir dosya
yönlendirilince aynı iş **78 saniyede başarıyla** bitti. Kod bu yüzden
geçici bir `stdin.txt` yazıp yönlendiriyor.

### Başarı nasıl anlaşılıyor

Çıkış kodu tek başına yetmez; metne bakılır:

```
Promotion Management successfully ended
> Job status  : Success
```

**Dikkat:** başarılı her nesne satırında `Promotion Status=No errors
detected` yazıyor. "error" sözcüğünü aramak **her başarılı işi hata
saydırır** — ilk yazılan desen tam olarak bunu yapıyordu. Bu yüzden önce
İYİ işaretlere bakılır, kötü sözcük aranmaz.

### `Partial Success` — nesne dökümüne bakılır (17.12.2026, saha)

`Partial Success` **tek başına "göç başarısız" demek değildir.** Gerçek bir
müşteri göçünde iskelet paketi (1326 nesne) bu durumu döndü ve uygulama 49
paketi iptal etti — oysa klasör ağacı kurulmuştu.

Sebep: `selectUser=all` + `selectGroup=all` bayrakları, ACL'de adı geçen
**her kullanıcı ve grubu** pakete sokuyor. Hedefte AD kimliği henüz kurulu
değilse, önceden tanımlı erişim seviyeleri (View, Schedule, Full Control)
zaten varsa ya da bir yetki satırı hedefte olmayan bir principal'ı anıyorsa
lcm_cli o nesneleri atlayıp işi kısmen başarılı bitirir.

Bu yüzden karar artık **nesne dökümüne** bakılarak veriliyor
(`cms_restore.is_sonucu`). lcm_cli taşınamayan her nesneyi zaten yazıyor;
eskiden bu satırlar hiç okunmuyor, kullanıcıya "ayrıntı: `00.result`" denip
bırakılıyordu.

| Ne düştü | Karar |
|---|---|
| Yetki/kimlik nesnesi (`User`, `UserGroup`, `AccessLevel`, `Role`, `Alias`) | **devam** — paket "kısmi" işaretlenir, gitmeyenler rapora yazılır |
| Yapı ya da içerik nesnesi (`Folder`, `Webi`, `Universe`, tanınmayan her tür) | **dur** — paket "hata", iskeletse kalanlara başlanmaz |
| Nesne dökümü hiç okunamadı | **dur** — kanıt yokken devam etmek sessiz eksik göç olur |
| İş kısmen başarılı ama dökümde gitmeyen nesne yok | **dur** — eksiğin ne olduğu belirlenemedi |
| Hiçbir nesne taşınmadı | **dur** |

Tür listesi **pozitiftir**: tanımadığımız bir tür engelleyici sayılır.
Yanılırsak göç durur, sessizce eksik gitmez.

"Sessiz eksik göç" yasağı korunuyor: artık hiçbir şey sessiz değil.
Taşınamayan her nesne adı, türü, CUID'i ve **SAP'ın kendi gerekçesiyle**
hem iş kaydına hem rapora (`GOC-RAPORU.md` → *Taşınamayan nesneler*)
yazılıyor. Eski katı davranış gerekiyorsa `--kismi-dur` (CLI) ya da
`partial_ok=False` (API) var.

Nesne satırı log'da yoksa **sonuç CSV'si** (`NN.result`) okunur: sütun
düzeni ölçülmediği için sütun sırasına değil içeriğe bakılır ve
başarısızlık yalnız açık bir hata metni varsa işaretlenir.

Konsol çıktısı artık `NN.stdout.txt` olarak diske de yazılıyor: nesne
dökümünü lcm_cli çoğu kez yalnız konsola basıyor, eskiden iş bitince
kayboluyordu.

**Biten bir göçün kaydı sonradan okunabilir.** CMS sayfasındaki
**Kayıtları çöz** düğmesi (ya da `cms_migrate.kayitlari_coz`) hedef
klasördeki `_loglar_dogrudan` / `_loglar_geri` / `_loglar` kayıtlarını
yeniden tarar ve `GOC-TASINAMAYANLAR.md` yazar. Göçü tekrar çalıştırmak
gerekmez.

### İskelet düşerse durulur

İskelet paketi **gerçekten** hata alırsa kalan paketlere **başlanmaz**.
Sebep: klasörler kurulmadan içerik yüklenirse LCM klasörleri içerikten
türetir; hedefte aynı adla elle açılmış bir klasör varsa ağaç ikiye bölünür
ve geri alması elle temizlik demektir.

### Canlıda doğrulandı (16.12.2026, laboratuvar / BI 2025)

İki paketlik tam bir göç (`00_iskelet` + `01_IQ Lab`) hedefe yüklendi:

- Her iki paket de `Job status : Success`, 78 sn ve 67 sn.
- `IQ Lab (Folder,5932,Ae7c7i20.EtFl8DBpzzH0i4); Resolution
  Status=**Mapped(IQ Lab)**` — klasör CUID ile **eşleşti**, kopyası
  oluşmadı. **Hiyerarşi korunuyor.**
- `IQ GROUPO - Bölge Ürün Ciro (Webi,6643,AeT2p.vNm9xBntMIxJhFick,
  **Scheduled Sub-instance**); Overwritten` — **yinelenen zamanlama geri
  yüklemede de geldi.** Zamanlamaların pakete girdiği daha önce ölçülmüştü;
  bu, geri tarafının da çalıştığını gösteriyor.
- Kullanıcı grupları `Mapped(Administrators)` / `Mapped(Everyone)` olarak
  eşleşti, kopyalanmadı.

---

## `~WebIntelligence` ve kişisel klasörler (16.12.2026)

Gerçek bir müşteri planında (1026 paket) birbirinden ayırt edilemeyen
onlarca `~WebIntelligence` satırı çıktı. Sunucuya soruldu:

```
F 5921 1009 Folder          ~WebIntelligence
O 1009   18 FavoritesFolder Administrator
```

**`~WebIntelligence` nedir:** her kullanıcının kişisel (Favorites) klasörü
içinde duran gizli bir klasör. Web Intelligence, belge düzenlenirken
taslak/kurtarma kopyalarını oraya kendi kendine yazar. İçerik adları
`IQ GROUPO - Bölge Ürün Ciro - 5953` gibi, aynı raporun nesne numarası
eklenmiş kopyalarıdır. Hedef ortama taşımanın bir faydası yoktur.

**Neden tek parçalı yol görünüyordu:** Java yardımcısı klasör haritasını
`SI_KIND='Folder'` ile kuruyordu. Kişisel klasörün türü `Folder` değil,
**`FavoritesFolder`**'dır. Üst klasör haritaya girmeyince `fullPathOf`
yukarı yürüyemiyor ve yol tek parçaya (`~WebIntelligence`) düşüyordu.
İkinci ve daha ağır sonucu: kişisel klasörlerdeki her nesne **"köksüz"**
sayılıyordu (müşteride 1289 nesne).

**Düzeltme ve ölçüm:** sorgu `SI_KIND IN ('Folder','FavoritesFolder')`
oldu, `TFOLDER` satırına 8. sütun olarak klasör türü eklendi (eski 7
sütunlu çıktı hâlâ okunur). Laboratuvarda ölçüldü:

```
TFOLDER 18   0    3 3 0  User Folders                                 Folder
TFOLDER 1009 18   1 0 0  User Folders/Administrator                   FavoritesFolder
TFOLDER 5921 1009 0 5 0  User Folders/Administrator/~WebIntelligence  Folder
```

43 klasör okundu (öncesinde 39), köksüz nesne sayısı **3**'e düştü.

Kategoriler (`Category` / `PersonalCategory`) bilerek dışarıda: onlar
içerme değil **etiketleme** hiyerarşisidir; yola karıştırılırsa aynı rapor
iki ayrı yerde görünür.

### Neden plandan kendiliğinden düşmüyorlar

`~WebIntelligence` ve `User Folders` zaten `SKIP_FOLDERS` listesinde. Ama
**içerik kuralı atlama listesini yener**: bir klasörde gerçek bir rapor
varsa atlanmaz. "Hiçbir rapor kaçmasın" kuralı bilerek önce gelir. Bu
yüzden eleme otomatik değil, **kullanıcının elinde**:

| Nerede | Nasıl |
|---|---|
| Arayüz | Plan ekranında satır satır işaretleme; «Sistem klasörlerini çıkar» / «Kişisel klasörleri çıkar» düğmeleri; süzme kutusu |
| Konsol | `--haric "User Folders/Ali/~WebIntelligence,Monitoring"` |
| Konsol | `--kisiselsiz` — tüm `User Folders/...`, `FavoritesFolder` ve `~WebIntelligence` klasörlerini içinde rapor olsa bile eler |

---

## Yerele indirmeden doğrudan hedef CMS'e göç

Kullanıcı talebi: *"indirme yapmadan da doğrudan hedef CMS'e yükleme
yapılabilmeli… bu sayede uygulamanın çalıştığı ortamda disk şişmez."*

Arayüzde **yöntem listesinin dördüncü seçeneği**: *"Doğrudan göç —
kaynaktan hedef CMS'e taşı (dosya üretilmez)"*. (v1.12.0'da "Göç
paketleri"nin altındaki bir onay kutusuydu; sayfanın adı "CMS'ten İndir",
düğmenin adı "İndir" olduğu için kullanıcı özelliğin eklenmediğini düşündü.
v1.13.0'da kendi yöntemi oldu, düğme o yöntemde "Taşı" yazıyor.)

`lcm_cli` karşılığı: `action=promote` + `Source_*` + `Destination_*`, ve
**`exportLocation` ile `importLocation`'ın hiç verilmemesi**. İkisi de
yoksa lcm_cli nesneleri kaynaktan okuyup doğrudan hedefe yazar.

| Anahtar | Değer |
|---|---|
| `action` | `promote` |
| `LCM_CMS` / `_userName` / `_password` / `_authentication` | promotion job'ın oluşacağı sistem — varsayılan **hedef** |
| `Source_CMS` / `_userName` / `_password` / `_authentication` | kaynak |
| `Destination_CMS` / `_userName` / `_password` / `_authentication` | hedef |
| `exportQueriesTotal` + `exportQuery1` | ne taşınacak (`SI_ID IN (...)`) |
| `Override` | `true` = hedefte varsa üstüne yaz |
| `jobName` | **benzersiz olmalı** (`GOCD_<n>_<koşuKimliği>`), yoksa FWB 00026 |

`LCM_*` neden hedef: gerçek bir yükseltmede `lcm_cli` yeni sürümün
sunucusunda bulunur ve SAP alt sürümden üst sürüme göçü üst sürümün
Promotion Management'ı ile yapar. Dosyalı dışa aktarımda `LCM_*` kaynaktır;
bu fark bilinçlidir.

### Canlıda doğrulandı (16.12.2026, laboratuvar / BI 2025)

`IQ Lab` klasörünün içeriği (`SI_ID IN (5936,6643)`) dosyasız taşındı:

- Çıkış kodu **0**, **95 saniye**, `Promotion Management successfully ended`
- `IQ Lab (Folder,5932); Resolution Status=**Mapped(IQ Lab)**` — hiyerarşi
  korundu, klasör kopyalanmadı
- `(Webi,6643,**Scheduled Sub-instance**); Overwritten` — **yinelenen
  zamanlama da taşındı**
- `IQDEMO_GROUPO.unx (DSL.Universe,5913)` ve `IQDEMO_GROUPO
  (CCIS.DataConnection,5912)` bağımlılık olarak geldi
- `Mapped(Administrators)` / `Mapped(Everyone)` — gruplar eşleşti
- **Çalışma klasörüne hiçbir `.lcmbiar` yazılmadı** (ayrıca denetlendi)

### Dosyalı yola göre farkı

| | Dosyalı (LCMBIAR) | Doğrudan |
|---|---|---|
| Diskte yer | rapor hacmi kadar | yalnız iş kaydı |
| Elde kalan | yeniden kullanılabilir paket | yok |
| Yarıda kalırsa | paketler durur, sonra yüklenir | hedefe **kısmen yazılmış** olur |
| Kaynak + hedef aynı anda erişilebilir olmalı mı | hayır | **evet** |

Bu yüzden ikisi de duruyor: ağ bölünmüş ortamlarda dosyalı yol tek
seçenek; aynı ağda ve dar diskte doğrudan yol daha pratiktir.

### Parça parça gider, kesilirse devam eder

`run_direct` paketleri **tek tek** yürütür — hepsini tek bir devasa promotion
job'a koymaz. Her paket için ayrı bir `lcm_cli` koşusu, ayrı `jobName`
(`GOCD_<sıra>_<koşuKimliği>`), ayrı iş kaydı ve sonuç dosyası vardır:

```
[1/37] 00_iskelet            (0 nesne)
[2/37] 01_Mali Isler         (12 nesne)
[3/37] 02_Satis Raporlari    (23 nesne)
```

Her paket bittiğinde durum `_durum.json`'a yazılır. İş kesilirse (Durdur,
ağ, kapanma) **aynı komut/düğme kaldığı paketten devam eder**; biten
paketler `ATLANDI (daha önce taşındı)` diye geçilir. Bu yüzden büyük bir
ortamı birkaç oturuma yayarak taşıyabilirsiniz.

`00_iskelet` **önce** gider; hata alırsa kalan paketlere **başlanmaz**
(dosyalı yoldaki kuralın aynısı: klasörler kurulmadan içerik giderse hedefte
ağaç ikiye bölünür).

Geçici `.properties` dosyası parolayı içermek zorundadır — `lcm_cli` onu
yalnız oradan okur — ve **iş biter bitmez silinir**. Çalışma klasörüne
yazılmaz; oraya yalnız iş kaydı, `_durum.json` ve `GOC-RAPORU.md` düşer.


## Yalnız değişenleri taşıma — tam göçten sonra (v2.7.0)

Tam göç bittikten sonra, canlıya geçişe kadar kaynakta çalışma sürer. Bu
kip kaynakta **bir tarihten sonra** oluşturulan ya da değişen nesneleri
bulur ve yalnız onları taşır. Arayüzde iki göç yönteminde de *«Yalnız şu
tarihten sonra değişenleri taşı»* kutusu, konsolda `--degisenler TARIH`.

Koşu elle başlatılır; parola kaydedilmez, zamanlanmış görev yoktur.

### Dayanak: `SI_UPDATE_TS` — ölçüldü

laboratuvar (BI 2025), 18.12.2026 14:54. Ayrı bir deneme klasöründe her işlem
yapıldı; önce ve sonra nesnenin `SI_UPDATE_TS`'i okundu.

| İşlem | `SI_UPDATE_TS` |
|---|---|
| Nesne oluşturma / kopyalama | yeni (oluşturma anı) |
| Nesneye yetki ekleme | nesnede **değişti** |
| Klasöre yetki ekleme | klasörde **değişti**; çocuklarda değişmedi |
| Nesneyi başka klasöre taşıma | nesnede **değişti**; iki klasörde de değişmedi |
| Nesneyi yeniden adlandırma, açıklamasını değiştirme | nesnede **değişti** |
| Klasörü yeniden adlandırma | klasörde **değişti** |
| Klasöre nesne ekleme / klasörden çıkarma | klasörde **değişmedi** |
| Yinelenen zamanlamanın her gün çalışması | **değişmedi** (kurulduğu andaki değer iki gün sonra aynıydı) |

Sonuç: nesnenin kendi damgası yeter. Klasörün damgası yalnız klasörün
**kendi** değişikliğini (yetki, ad, yeni açılma) gösterir; içeriğini
göstermez. Zamanlamalar her çalışmada yeniden gitmez.

Değer SDK'dan `java.util.Date` olarak gelir; Java yardımcısı onu epoch
milisaniyesi olarak yazar (`TTS <id> <ms> <tür> <ad>`), karşılaştırma bu
makinenin yerel saatiyle girilen eşikle yapılır.

### Universe ve bağlantılar ayrı durur

Universe ve bağlantılar `CI_INFOOBJECTS`'te değil `CI_APPOBJECTS`'tedir;
klasör taraması onları **hiç görmez**. Tam göçte yalnız raporların
bağımlılığı olarak geliyorlardı. Fark kipinde bu iki sorun çıkarır:

1. Raporu değişmeyen bir universe değişmiş olabilir — bağımlılık yoluyla
   hiç gelmez.
2. Bağımlılıklar açıkken taşınan her rapor universe'ünü **ve bağlantısını**
   hedefte üzerine yazar. Gerçek bir göçün kaydında sayıldı: bağlantı,
   545 işin hepsinde `Overwritten` + `Commit is successful`. Hedefte yeni
   veritabanına çevrilmiş bir bağlantı böylece geri ezilir.

Çözüm: universe'ler kendi `SI_UPDATE_TS`'leriyle taranır (`TAPP` satırları)
ve değişenler **ayrı bir işte**, klasörlerden sonra ve raporlardan önce
gider. Ölçüldü (18.12.2026 15:24):

```
exportQuery1=SELECT * FROM CI_APPOBJECTS WHERE SI_ID IN (6009)
exportDependencies=false
→ Job summary : 1 DSL.Universe   ·   Overwritten   ·   Job status : Success
```

Bağlantı işe girmedi; koşudan önce ve sonra bağlantının `SI_UPDATE_TS`'i
aynıydı. Değişen **bağlantılar taşınmaz**, yalnız bildirilir.

Küçük bir tuzak: sorguda `SI_KIND='DSL.Universe'` ile eşleşen UNX için SDK
`getKind()` çağrısı `DSL.MetaDataFile` döndürür. İkisi de universe sayılır.

Bağımlılıklar açık bırakılırsa kayda `!!!` ile başlayan bir uyarı düşer.

### Kaynakta silinenler

Promotion Management hedefte silme yapmaz. Ama silinen nesne kaynağın Geri
Dönüşüm Kutusu'nda `SI_KIND='RecycleBin'` türünde, adı
`<eski ad> - <eski id>` olan ve damgası **silinme anını** gösteren bir
nesneye dönüşür (ölçüldü, 18.12.2026 15:31). Fark kipi bunları taşımaz;
«kaynakta silinen» başlığıyla listeler. Hedefte elle silinir. Kutu
boşaltıldıysa liste boş gelir.

### Koşunun akışı

1. Kaynak ağacı okunur; eşik (`>=`) ve sonrasında değişenler ayrılır.
   Damgası okunamayan nesne **değişmiş sayılır** (fazladan giden nesne
   zaman kaybıdır, atlanan nesne sessiz eksik göçtür) ve sayısı bildirilir.
   Ağaçta hiç damga yoksa (eski Java yardımcısı) koşu **reddedilir**;
   "değişen yok" denmez.
2. Plan kurulur: değişen klasörler (iskelet işi) → değişen universe'ler →
   klasör başına değişen nesneler ve zamanlamalar. Yalnız zamanlaması
   değişen klasör de iş alır.
3. Değişenler kayda adlarıyla dökülür: **plana giren**, **kapsam dışı**
   (sistem klasöründe, seçilmeyen klasörde ya da bağlantı) ve **kaynakta
   silinen** ayrı ayrı. Tam liste `FARK-DEGISENLER.md` dosyasındadır.
4. İşler her zamanki gibi tek tek gider; sonunda net durum yazılır.

### Kayıtlar ayrı klasörde

Fark koşusu, verilen kayıt klasörünün altında `fark-YYYYAAGG-SSDDSS` açar.
Tam göçün kayıt klasörüne yazılsaydı iki şey bozulurdu: durum kaydı iş
dosya adına göre tutulduğu için aynı adlı iş "daha önce taşındı" diye
**atlanırdı**, ve tam göçün `NN.result` kayıtları ezilirdi.

### Bir sonraki koşunun tarihi

Koşu **eksiksiz** biterse (her iş `tamam` ya da yalnız kullanıcı/grup
düştüğü için `kismi`) ve plandan iş çıkarılmadıysa, koşunun **başlangıç**
anı kayıt klasöründeki `_fark.json`'a yazılır. Bir sonraki koşuda tarih
ondan bir saat geri önerilir (konsolda `--degisenler son`). Hata alan,
yarıda kalan ya da plandan iş çıkarılan koşu kaydı ilerletmez: aynı aralık
yeniden taranır.

Bir saatlik pay saat farkı içindir: eşik bu makinenin saatiyle tutulur,
damgalar kaynak sunucunun saatiyle yazılır. Kaynak saati geri kalıyorsa
aradaki fark kadar değişiklik kaçar. Payın bedeli, son koşudan önceki bir
saatte değişenlerin bir kez daha gönderilmesidir (üzerine yazılır).

Kayıt yalnız sunucu adlarını taşır. Başka bir kaynak/hedef için tutulmuş
kayıttan tarih önerilmez.

**İlk koşu** için böyle bir kayıt yoktur. Tarih alanı rastgele bir
varsayılanda unutulursa tam göç ile o tarih arasındaki değişiklikler
sessizce kaçar ve kayıt ilerlediği için bir daha aranmaz. Bu yüzden arayüz
ilk tarihi kayıt klasöründeki **en eski iş kaydının** zamanından (tam göçün
ilk işi; bir saat geri) önerir ve başlamadan önce tarihi **onaylatır**.
Öneri yalnız öneridir: göç o klasöre birkaç oturumda yazıldıysa gerçek
başlangıç daha eski olabilir. Konsolda tarih her zaman açıkça yazılır.

### Seçimin kapsamı genişledi (tam göçü de etkiler)

Arayüzün 2. adımındaki klasör listesi yalnız **WebI raporu olan**
klasörleri gösterir. Altında yalnız Excel, PDF ya da yayın duran klasör
listede yoktur, seçilemez ve plan tam yol eşleşmesi aradığı için içeriği
dışarıda kalıyordu. Artık listede görünmeyen klasör, listede görünen **en
yakın atası seçiliyse** kapsama girer ve kayda yazılır. Bilerek işareti
kaldırılan klasörün altı dışarıda kalmaya devam eder.

### Ölçülemeyenler

Laboratuvar tek sunuculu (kaynak = hedef) olduğu için:

- Taşıma işlemi **kaynaktaki** nesnenin damgasını değiştiriyor mu?
  Değiştirmemesi beklenir. Değiştiriyorsa bir koşuda taşınanlar sonraki
  koşuda yeniden listelenir.
- Yeni bir yinelenen zamanlama hedefe çalışır mı, duraklatılmış mı gelir?
- Universe güvenlik profili tek başına değişince universe'ün damgası
  değişir mi?

Uçtan uca denemeler (aynı sistem, 18.12.2026): 2 klasör + 2 rapor → 3 iş,
3'ü `tamam`, 4 nesnenin 4'ü gitti; 1 universe → 1 iş `tamam`, bağlantı
dokunulmadı; 9 silinen nesne adıyla listelendi.
