# Semantic Layer SDK (yerel kurulum)

Bu klasör, universe içeriğini (tablo/kolon ve nesne→SQL eşlemesi) okumak için
gereken **SAP Semantic Layer Java SDK** jar'larını içerir.

## Nereden geldi

Client Tools installer'da "Information Design Tool SDK" bileşeni seçilmemişti ve
kurulum Modify edilemedi. Ancak bileşenin paketi zaten indirilmiş hâlde installer
önbelleğinde duruyordu:

    InstallData\InstallCache\dsl.informationdesigntool_sdk-4.0-core-nu\14.3.4.5236\content.cab

`expand.exe` ile açılıp jar'lar `lib/` altına alındı (installer'ın yapacağı işin
aynısı; yalnızca dosya kopyalama). Lisans açısından bu, zaten sahip olunan
kurulumun bir bileşenidir — SDK dışarıdan indirilmedi.

## Doğrulama

- `com.sap.sl.sdk.authoring.jar` + `com.sap.sl.sdk.framework.jar` mevcut
- Gerekli sınıflar: SlContext, CmsSessionService, CmsResourceService,
  LocalResourceService, DataFoundation, Table, Column, RelationalBusinessLayer,
  Dimension, Measure
- `probe/SdkProbe.java` bunlara karşı **derlendi** ve BOE'nin gömülü SAP JVM'i
  (Java 8) ile **çalıştırıldı**; tüm sınıflar çözüldü.

## Kullanım (planlanan UniverseReader akışı)

    SlContext ctx = SlContext.create();
    ctx.getService(CmsSessionService.class).setSession(enterpriseSession);
    CmsResourceService cms = ctx.getService(CmsResourceService.class);
    cms.retrieveUniverse(cmsPath + "/" + unxName, tempFolder, true);   // şifreyi çözer
    LocalResourceService lrs = ctx.getService(LocalResourceService.class);
    DataFoundation df = (DataFoundation) lrs.load(dfxPath);
    for (Table t : df.getTables()) for (Column c : t.getColumns()) { ... }

ÖNEMLİ: Şifre çözümü CMS oturumu gerektirir; LCMBIAR'dan çıkarılan .unx tek
başına açılamaz.

## Notlar

- `doc/sl_sdk_javadoc.zip` — resmi javadoc
- `lib/com.sap.sl.sdk.authoring.samples.source.jar` — SAP'nin 24 örnek sınıfı
  (ConversionApplication.java gerçek kullanımı gösteriyor)
- `_cab/` ham çıkarma klasörüdür; `lib/` yeterlidir.
