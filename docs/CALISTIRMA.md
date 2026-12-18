# Uygulama açılmıyorsa — çalıştırma seçenekleri

`dist\WebiRaporAnaliz-tekdosya.exe` açılmıyorsa (**"Access is denied"** / sessizce
kapanma), sorun büyük olasılıkla **Symantec Endpoint Protection**'dır.

**Neden:** Tek dosyalık (onefile) PyInstaller exe'si, çalışırken kendini
`%TEMP%\_MEIxxxxx` klasörüne açıp oradan Python çalıştırır. SEP'in davranışsal
motoru (SONAR) bunu "kendini açıp temp'ten kod çalıştıran imzasız program"
olarak görür ve engeller. Dosya izinlerinizde bir sorun yok (hesabınızın
exe üzerinde FullControl yetkisi var) — engel antivirüs kaynaklıdır.

## ⚠ "Failed to load Python DLL" hatası alıyorsanız

Bu hata **tek dosyalık (onefile) exe'ye özgüdür** ve teşhisi kesinleştirir:
exe kendini `%TEMP%\_MEIxxxxx` altına açar, **antivirüs oradaki
`python313.dll`'i siler**, exe de yükleyemeyip bu hatayı verir.

Çözüm: onefile sürümünü kullanmayın. Aşağıdaki iki yoldan biri.

### En kolay: Calistir.bat (çift tıklayın)

    Calistir.bat

PyInstaller exe'si hiç devreye girmez; doğrudan kurulu Python ile çalışır.
Antivirüs için görünmez. Gerekirse eksik `openpyxl` paketini kendi kurar.

### Klasör sürümü

    dist\WebiRaporAnaliz\WebiRaporAnaliz.exe

Kendini temp'e açmaz (tüm DLL'ler `_internal` klasöründe hazır durur),
bu yüzden yukarıdaki hata oluşmaz.

## Önce şunu kontrol edin: exe'yi tek başına mı kopyaladınız?

En sık karşılaşılan hata bu. Klasör sürümünde `WebiRaporAnaliz.exe`
**tek başına taşınamaz** — yanındaki `_internal` klasörüne (içinde
`python313.dll` dahil ~1071 dosya) ihtiyacı vardır. Yalnız exe kopyalanırsa:

    Failed to load Python DLL 'C:\...\_internal\python313.dll'
    LoadLibrary: The specified module could not be found.

Yoldaki `_internal`'in **exe'nin bulunduğu klasörün altında** aranmasına
dikkat edin; oradan hangi klasörün kopyalandığı anlaşılır.

**Çözüm:** `WebiRaporAnaliz-klasor-surumu.zip` dosyasını hedef makineye
kopyalayıp orada açın. Tek dosya taşındığı için bölünmesi mümkün değildir.

Bu hata PyInstaller'ın açılış yükleyicisinde, uygulamanın kendi kodu
çalışmaya başlamadan önce oluşur; bu yüzden uygulama içinde yakalanıp
anlaşılır bir mesaja çevrilemez.

## Sebebi bulamıyorsanız: Tanila.ps1

Klasörün içindeki `Tanila.ps1` dosyasına sağ tıklayıp **"Run with PowerShell"**
seçin. İşletim sistemi sürümünü, dosya bütünlüğünü, VC++ / Universal CRT
çalışma zamanlarını kontrol eder ve `python313.dll`'i gerçekten yüklemeyi
deneyip sebebi söyler. Hiçbir şeyi değiştirmez.

## Seçenek 1 — Klasör sürümü (önerilen, AV dostu)

    dist\WebiRaporAnaliz\WebiRaporAnaliz.exe
    dist\WebiRaporAnaliz-klasor-surumu.zip   ← taşımak için bunu kullanın

Kendini temp'e açmaz; dosyalar zaten klasörde durur. SEP heuristiğini
tetikleme olasılığı çok daha düşüktür. Klasörün tamamını taşıyın (~75 MB).

`.\build.ps1` varsayılan olarak bu sürümü üretir.

## Seçenek 2 — Kaynaktan çalıştır (AV'yi hiç ilgilendirmez)

    .\run.ps1

Python zaten kurulu ve güvenilir bir uygulamadır; PyInstaller paketi devreye
girmediği için AV engeli oluşmaz. Tek gereksinim:

    pip install -r requirements.txt

## Önce buraya bakın: açılış hata kaydı

Uygulama pencere açmadan kapanıyorsa artık iz bırakır — hatayı bir uyarı
kutusunda gösterir ve şu dosyaya yazar:

    %APPDATA%\WebiRaporAnaliz\son_hata.log

Dosya varsa içeriği sorunu doğrudan söyler; yoksa sorun Python tarafında değil,
exe'nin hiç başlatılamamasıdır (aşağıdaki antivirüs maddelerine bakın).

## Seçenek 3 — IT'den istisna isteyin (kalıcı çözüm)

Kurumsal SEP konsolundan **hash tabanlı istisna** eklenmesini isteyin.
Talep için gereken bilgi:

    Dosya : WebiRaporAnaliz.exe
    Yol   : <proje>\dist\WebiRaporAnaliz\WebiRaporAnaliz.exe
    SHA256: (aşağıdaki komutla alın)

    Get-FileHash "dist\WebiRaporAnaliz\WebiRaporAnaliz.exe" -Algorithm SHA256

Not: Uygulama her derlemede yeniden oluştuğu için hash değişir; kalıcı çözüm
istiyorsanız IT'den **klasör bazlı** istisna (proje klasörü) isteyin.

## Seçenek 4 — Kod imzalama

Kurumunuzun kod imzalama sertifikası varsa exe imzalanabilir; imzalı
uygulamalar AV tarafından çok daha az engellenir.

    signtool sign /f sertifika.pfx /p <parola> /fd SHA256 dist\WebiRaporAnaliz\WebiRaporAnaliz.exe
