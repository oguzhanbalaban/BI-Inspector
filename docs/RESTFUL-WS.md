# RESTful Web Services — fizibilite araştırması

**Soru:** Raporları CMS'ten çekmek uzun sürüyor. Rapor **yapısını**, raporun
içindeki **veriyi taşımadan** okumak mümkün mü?

**Kısa cevap:** Evet, `/biprws/raylight/v1` bunu yapar. Ama önce ortamınızda
açık mı, ölçmek gerekir. Bunun için `tools/restws-probe/restws_probe.py`
yazıldı — **yalnız okur, hiçbir şeyi değiştirmez.**

> Bu belge bir *karar* değil, bir *fizibilite*dir. Uygulamaya eklenip
> eklenmeyeceği sondanın canlı ortamdaki sonucuna göre kararlaştırılacak.

---

## 1. Sorunun ölçüsü

Bugün rapor yapısı iki yoldan geliyor ve **ikisi de raporun tamamını
indiriyor**: Promotion Manager (LCMBIAR) ve doğrudan `.wid` indirme.

36,7 MB'lık gerçek bir `.lcmbiar` açıldı (4 rapor, akışlar toplamı 93 MB):

| Akış | Boyut | Pay |
|---|---:|---:|
| `DP_Data` — raporun içinde saklanan **son yenileme sonucu** | 63,7 MB | **%68,5** |
| `DOCSPEC` + `DP_Generic` + `WDMGraph` + `DocumentVariable` — **uygulamanın okuduğu** | 4,7 MB | **%5,1** |
| `DSManager`, `DP_DSL`, gömülü resimler | 24,6 MB | %26,4 |

Yani taşınan şeyin üçte ikisi analiz için gereksiz. RESTful WS bu kısmı hiç
göndermez.

## 2. Kanıt: uçlar ne veriyor

Resmi SDK kılavuzundan (*SAP BusinessObjects RESTful Web Service SDK User
Guide for Web Intelligence and the BI Semantic Layer*, 4.3 SP2, 720 sayfa)
çıkarıldı — tahmin değil.

**Kök:** `http://<sunucu>:6405/biprws` · **Oturum:** `POST /biprws/logon/long`
→ `X-SAP-LogonToken` başlığı

| Uç | Verdiği |
|---|---|
| `GET /raylight/v1/documents?limit=&offset=` | Belge listesi: `id`, `cuid`, `name`, `folderId`, `total` |
| `GET /raylight/v1/documents/{id}/dataproviders` | Belgedeki sorgular |
| `GET /raylight/v1/documents/{id}/dataproviders/{dpId}` | **Asıl olan bu** (aşağıda) |
| `GET /raylight/v1/documents/{id}/variables/{id}` | Rapor değişkenleri |
| `GET /raylight/v1/documents/{id}/reports` | Rapor sekmeleri |
| `GET /raylight/v1/documents/{id}/dataobjects/{dpId}.{doId}` | Tek nesne ayrıntısı |

Bir data provider yanıtı (kılavuzdaki örnekten):

```xml
<dataprovider>
  <id>DP0</id>
  <name>named cell</name>
  <dataSourceId>11835</dataSourceId>
  <dataSourceType>excel</dataSourceType>
  <dictionary>
    <expression dataType="Numeric" qualification="Measure">
      <id>DP0.DO4</id>
      <name>Units</name>
      <dataSourceObjectId>DS0.DO4</dataSourceObjectId>
      <formulaLanguageId>[Units]</formulaLanguageId>
      <aggregationFunction>Sum</aggregationFunction>
    </expression>
  </dictionary>
</dataprovider>
```

`dataSourceType` alabildiği değerler: **`unx`, `unv`, `fhsql`, `excel`,
`bex`, `is`**.

## 3. Artıları

- **Veri taşınmıyor.** Ölçülen %68'lik `DP_Data` hiç gönderilmiyor.
- **`dataSourceObjectId` var.** Bu, sorgu nesnesinin **universe nesne
  kimliği**. Uygulamanın lineage eşleştirmesi bugün önce kimliğe, sonra ada
  bakıyor; kimlik geldiğinde eşleşmeler **"olası"dan "kesin"e** çıkar.
- **`dataSourceType` serbest SQL sorusunu kesin cevaplıyor.** Bugün bunu
  "sorguda universe adı yok" diye *çıkarsıyoruz*; REST doğrudan `fhsql`
  diyor. Aynı şekilde `excel` ve `bex` sağlayıcılar da ayrışır.
- **`aggregationFunction` hazır geliyor** — "toplaması olmayan ölçü"
  denetimi için ikinci bir kaynak.
- **Java/SDK gerekmiyor.** Bugün CMS indirme BOE Java SDK'sına, universe
  okuma SL SDK'sına bağlı. REST için sadece HTTP yeter — exe küçülür,
  kurulum bağımlılığı azalır.
- **Sayfalanabilir ve paralelleştirilebilir**; HTTP olduğu için tekrar
  denemesi de basit.

## 4. Eksileri — ve dürüst sınırlar

- **`SI_UPDATE_TS` yok.** `/documents` yanıtı güncelleme zamanı vermiyor;
  bugünkü **artımlı indirme** doğrudan kurulamaz. Çözüm: zaman damgasını CMS
  sorgusundan (`/biprws/infostore` ya da mevcut Java indirici) ayrıca almak.
  Yani REST tek başına bugünkü artımlılığı KARŞILAMAZ.
- **Rapor içi katman eksik kalabilir.** Uygulama bugün `DOCSPEC`'ten
  *"bu nesne raporun bir bloğunda gerçekten kullanılıyor mu"* bilgisini
  çıkarıyor (105 nesnenin 56'sı kullanılıyor, 41'i çekilip atılıyor — ölçüldü).
  REST'te bunun karşılığı `reports/{id}/elements` altındadır ve **rapor
  başına çok sayıda ek çağrı** demektir. Belge başına 2 çağrı yerine
  20+ çağrıya çıkarsa hız avantajı erir. **Bu ölçülmeden karar verilmemeli.**
- **Universe içeriği gelmiyor.** Tablo/kolon eşlemesi için SL SDK yolu
  (`UniverseReader`) yine gerekli. REST'in `/sl/v1` tarafı var ama farklı bir
  iş; bu araştırmanın kapsamı dışında.
- **Servisin açık olması gerekir.** RESTful WS ya WACS'ta ya Tomcat'te
  dağıtılmış olmalı. Birçok kurumda kapalıdır (bkz. kontrol listesi).
- **Yetki ayrı.** Kullanıcının "RESTful Web Service" erişim hakkı olmalı;
  CMC'de rapor görme yetkisi tek başına yetmeyebilir.
- **Sürüm farkları.** Uçların bir kısmı 4.2'de yok, 4.3 SP2+ ile geldi.
  Sonda hangi sürümde ne çalıştığını ölçer.

## 5. Canlı ortamda kontrol listesi

Sondayı çalıştırmadan önce ya da sonda düştüğünde bakılacaklar:

### CMC'de
1. **Servers ▸ Web Application Container Service (WACS)** çalışıyor mu?
   Yoksa RESTful WS Tomcat'e dağıtılmış olabilir — o zaman port 6405 değil,
   **8080** olur.
2. WACS'ın **Properties**'inde `RESTful Web Service` bileşeni listede mi?
   (WACS ▸ sağ tık ▸ Properties ▸ *Services*)
3. **HTTP port** kaç? Varsayılan **6405**. WACS Properties'te yazar.
4. Kullanıcıya **"RESTful Web Service"** uygulama hakkı verilmiş mi?
   *Applications ▸ RESTful Web Service ▸ User Security*
5. Raporlar üzerinde **View** hakkı var mı? (Sonda yalnız okur ama okumak
   için de yetki gerekir.)

### Tarayıcıdan hızlı doğrulama
Şu adresi açın:
```
http://<sunucu>:6405/biprws/logon/long
```
- **XML şablon geliyorsa** → RESTful WS ayakta, sonda çalışabilir.
- **404** → servis dağıtılmamış.
- **Bağlanamıyor** → port kapalı ya da güvenlik duvarı engelliyor.

### Güvenlik duvarı / ağ
6. İş makinenizden sunucunun **6405** portuna erişim var mı?
   `Test-NetConnection <sunucu> -Port 6405`
7. HTTPS zorunluysa `--https` ile deneyin (port genelde 6405 ya da 8443).

### Sürüm
8. CMC ▸ *About*'tan BI sürümünü not edin. **4.3 SP2 ve üstü** en geniş uç
   kümesine sahip; 4.2'de bazı uçlar yok.

## 6. Sondayı çalıştırma

```powershell
python tools\restws-probe\restws_probe.py --host sapbo.kurum.local --user Administrator --ornek 25 --json sonda.json
```

Parola **sorulur**: ekrana yazılmaz, diske yazılmaz, komut satırına girmez
(işlem listesinde görünmesin diye). Yalnız `GET` yapar; tek `POST`'u oturum
açma ve kapamadır.

Çıkış kodları: **0** = ölçüm tamam · **2** = erişilemedi/yetki yok.

Sonda şunları söyler: port açık mı, `/biprws` yanıt veriyor mu, oturum
açılıyor mu, kaç belge var, örnek belgeler **kaç saniyede** okunuyor, belge
başına **kaç KB** iniyor, ve hangi `dataSourceType`'lar var (`fhsql`
bulursa ayrıca uyarır).

Sonunda 500 / 1000 / 2000 belge için kaba süre tahmini verir. **Bunu
uygulamadaki CMS ▸ İndir süresiyle karşılaştırın** — kararı o karşılaştırma
verecek.

## 7. Karar için eşik

REST yolunu uygulamaya eklemek şu üçü birden sağlanırsa anlamlı:

1. Sonda **çalışıyor** (servis açık, yetki var);
2. Belge başına süre, `.wid` indirmeden **belirgin biçimde** kısa;
3. Rapor içi kullanım bilgisi (`reports/{id}/elements`) makul sayıda ek
   çağrıyla alınabiliyor — yoksa lineage zinciri REST'te bugünkünden **eksik**
   olur ve hız uğruna doğruluk kaybedilir. Bu depoda o takas yapılmaz.

Aksi hâlde bugünkü doğrudan `.wid` indirme (artımlı + paralel) daha iyi bir
denge olarak kalır.

---

## Ölçüm kaydı

- Sonda **sahte bir BO sunucusuna** karşı uçtan uca sınandı: oturum, belge
  sayfalama, `dataproviders`, `dataSourceType` ayrımı (`unx` / `fhsql`),
  nesne sayımı, JSON çıktısı.
- Hata yolları da sınandı: kapalı port, `/biprws` yok (WACS ipucu verir),
  oturum reddi (yetki ipucu verir) — üçünde de çıkış kodu 2.
- Testler `tests/run_unit_tests.py` içinde (`test_restws_sonda*`); canlı CMS
  gerekmez.
- **Canlı ortamda henüz ÇALIŞTIRILMADI** — geliştirme makinesinden kurum
  ağına erişim yok. İlk gerçek ölçüm sizin çalıştırmanızla gelecek.
