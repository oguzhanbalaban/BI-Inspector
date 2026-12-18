# Uygulamayı .exe olarak derler (PyInstaller).
#   > .\build.ps1                    # klasör sürümü + ZIP + kurulum paketi
#   > .\build.ps1 -SkipInstaller     # kurulum paketini atla (hızlı deneme)
#   > .\build.ps1 -Mode onefile      # tek dosya sürümü
#   > .\build.ps1 -Mode both         # hepsi
#
# Bütün çıktılar TEK klasörde toplanır:
#   dist\BI-Inspector-Kurulum.exe           ← BAŞKA MAKİNEYE BUNU GÖTÜRÜN
#   dist\BI-Inspector\BI-Inspector.exe   ← burada çalıştırmak için
#   dist\BI-Inspector-klasor-surumu.zip     ← kurulum istemeyenler için
#   dist\BI-Inspector-tekdosya.exe          ← yalnız -Mode onefile/both ile
#
# Not: PyInstaller ve javac ilerleme çıktısını stderr'e yazar. PowerShell 5.1'de
# bu, ErrorActionPreference='Stop' ile birleşince derlemeyi yarıda keser; bu
# yüzden yerel komutlar sırasında 'Continue' kullanıp $LASTEXITCODE'u elle
# kontrol ediyoruz.
param(
    # onedir : dist\BI-Inspector\BI-Inspector.exe   (varsayilan, AV dostu)
    # onefile: dist\BI-Inspector-tekdosya.exe          (Symantec engelleyebilir)
    # both   : ikisi birden
    [ValidateSet("onedir", "onefile", "both")][string]$Mode = "onedir",
    # Kurulum paketi ~15 sn ek sürer; hızlı denemelerde atlamak için
    [switch]$SkipInstaller
)
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $here
$ErrorActionPreference = "Continue"

# Tum ciktilar TEK klasorde: dist\
# (Once onedir dist_onedir\ altina yaziliyordu; iki ayri klasorde iki ayri exe
#  olmasi karisikliga yol aciyordu. Eski duzenin kalintilarini temizle.)
Remove-Item "dist_onedir" -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item "dist\BI-Inspector.exe" -Force -ErrorAction SilentlyContinue
# Uygulamanin ESKI adiyla uretilmis ciktilar (WebiRaporAnaliz*): yanlislikla
# eski exe dagitilmasin diye silinir. Hepsi derleme ciktisidir, yeniden uretilir.
Remove-Item "dist\WebiRaporAnaliz*" -Recurse -Force -ErrorAction SilentlyContinue

# --- PyInstaller kurulu mu? (yoksa "No module named PyInstaller" ile patlardi) ---
& python -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('PyInstaller') else 1)"
if ($LASTEXITCODE -ne 0) {
    Write-Host "PyInstaller bulunamadi - kuruluyor..." -ForegroundColor Yellow
    & python -m pip install --quiet pyinstaller
    if ($LASTEXITCODE -ne 0) {
        Write-Host "HATA: PyInstaller kurulamadi. Elle deneyin: python -m pip install pyinstaller" -ForegroundColor Red
        exit 1
    }
}

# --- CMS indirici Java yardımcısını derle (BOE SDK varsa) ---
$boeRoot = "C:\Program Files (x86)\SAP BusinessObjects\SAP BusinessObjects Enterprise XI 4.0"
$boeLib = "$boeRoot\java\lib"
$helperOut = "tools\cms-downloader\build"

# javac: PATH'te olmayabilir. SAP'nin gomulu JVM'i Java 8 JDK'sidir ve
# --release 8 icin zaten dogru surumdur; once onu deneriz.
$javac = $null
$javacCands = @(
    (Get-Command javac -ErrorAction SilentlyContinue | ForEach-Object { $_.Source }),
    "$boeRoot\win64_x64\sapjvm\bin\javac.exe",
    "$boeRoot\win32_x86\sapjvm\bin\javac.exe",
    $(if ($env:JAVA_HOME) { Join-Path $env:JAVA_HOME "bin\javac.exe" })
)
foreach ($c in $javacCands) {
    if ($c -and (Test-Path $c)) { $javac = $c; break }
}

# Hedef Java 8'dir (BO sunucularindaki gomulu SAP JVM). Bunu JDK 9+ icin
# "--release 8" saglar; javac'in KENDISI 8 ise o bayrak YOKTUR ("invalid flag:
# --release") ve zaten gereksizdir - varsayilan ciktisi 8'dir.
$javacRelease = @()
if ($javac) {
    $vOut = (& $javac -version 2>&1 | ForEach-Object { $_.ToString() }) -join ' '
    $maj = 0
    if ($vOut -match 'javac\s+(\d+)(?:\.(\d+))?') {
        $maj = [int]$Matches[1]
        if ($maj -eq 1 -and $Matches[2]) { $maj = [int]$Matches[2] }   # "javac 1.8.0_421"
    }
    if ($maj -ge 9) { $javacRelease = @("--release", "8") }
    Write-Host ("javac: {0} (Java {1})" -f $javac, $maj) -ForegroundColor DarkGray
} else {
    Write-Host "javac bulunamadi - Java yardimcilari derlenemeyecek." -ForegroundColor Yellow
}
if ($javac -and (Test-Path "$boeLib\cesession.jar")) {
    Write-Host "CMS indirici (Java) derleniyor..." -ForegroundColor Cyan
    $cp = (Get-ChildItem "$boeLib\*.jar" | ForEach-Object { $_.FullName }) -join ';'
    New-Item -ItemType Directory -Force $helperOut | Out-Null
    # ONEMLI: cikti Java 8 olmali. BO sunucularindaki gomulu SAP JVM Java 8'dir;
    # daha yeni bir surumle derlenirse sunucuda UnsupportedClassVersionError verir.
    # Bunu $javacRelease saglar (JDK 9+ icin "--release 8", javac 8 ise bos).
    & $javac @javacRelease -encoding UTF-8 -nowarn -classpath $cp -d $helperOut `
        "tools\cms-downloader\CmsDownloader.java"
    if ($LASTEXITCODE -ne 0) { Write-Host "UYARI: Java yardimcisi derlenemedi." -ForegroundColor Yellow }
} else {
    Write-Host "BOE SDK bulunamadi - CMS indirici atlaniyor." -ForegroundColor Yellow
}

# --- Universe okuyucu (Semantic Layer SDK gerekir) ---
# SL SDK ya depo icine cikarilmis (tools\slsdk\lib) ya da Client Tools ile
# kurulmus olur; ikincisinde jar'lar SL SDK\eclipse\plugins altindadir.
$uniOut = "tools\universe-reader\build"
$slLib = $null
foreach ($c in @("tools\slsdk\lib", "$boeRoot\SL SDK\eclipse\plugins", "$boeRoot\SL SDK\java")) {
    if (Test-Path $c) {
        if (Get-ChildItem "$c\*.jar" -ErrorAction SilentlyContinue | Select-Object -First 1) {
            $slLib = $c; break
        }
    }
}
if ($javac -and $slLib -and (Test-Path "$boeLib\cesession.jar")) {
    Write-Host "Universe okuyucu (Java) derleniyor... [$slLib]" -ForegroundColor Cyan
    New-Item -ItemType Directory -Force $uniOut | Out-Null
    # Joker classpath: 144 jar tek tek yazilirsa komut satiri sinirini asar
    & $javac @javacRelease -encoding UTF-8 -nowarn -cp "$slLib\*;$boeLib\*" `
        -d $uniOut "tools\universe-reader\UniverseReader.java"
    if ($LASTEXITCODE -ne 0) { Write-Host "UYARI: Universe okuyucu derlenemedi." -ForegroundColor Yellow }
} else {
    Write-Host "Semantic Layer SDK yok - universe okuyucu atlaniyor." -ForegroundColor Yellow
}

# --- PyInstaller ---
# NOT: --name her surumde ayri veriliyor (onefile farkli adla ayni klasore yazar).
$common = @(
    "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--paths", "src",
    "--collect-submodules", "webi_inspector", "--hidden-import", "openpyxl"
)
# Exe'nin dosya ozellikleri (ad, surum, yazar, telif) - tek kaynak: kimlik.py
& python installer\surum_bilgisi.py "build\surum-bilgisi.txt" "BI-Inspector" "BI-Inspector.exe"
if ($LASTEXITCODE -ne 0) { Write-Host "HATA: surum bilgisi uretilemedi." -ForegroundColor Red; exit 1 }
# MUTLAK yol: --specpath verildiginde goreli yollar ona gore cozulur.
$common += @("--version-file", (Resolve-Path "build\surum-bilgisi.txt").Path)

# Kullanilmayan agir paketleri DISLA.
#
# NEDEN: openpyxl bunlari ISTEGE BAGLI olarak import ediyor (PIL yalniz
# hucreye resim eklemek, lxml daha hizli XML arka ucu, numpy/pandas kopru
# icin). Bizim kodumuz hicbirini kullanmiyor - kaynakta tek import yok.
# Ama PyInstaller derleme makinesinde kuruluysa hepsini paketliyordu; sonuc:
# ayni commit bir makinede 17 MB, digerinde 33 MB exe uretiyordu
# (numpy'nin OpenBLAS dll'i tek basina 19,5 MB).
#
# Bir donem bu boyut farki "eksik derleme" sanildi; degildi. Disliyoruz ki
# cikti hangi makinede derlenirse derlensin AYNI olsun.
foreach ($m in @("numpy", "scipy", "pandas", "PIL", "lxml", "matplotlib")) {
    $common += @("--exclude-module", $m)
}

# Qt arayuzu PySide6 ile gelir ama BES moduluyle calisir: QtCore, QtGui,
# QtWidgets ve sema disa aktarimi icin QtSvg (+ Tk yedegi icin tkinter).
#
# NEDEN DISLAMA: PyInstaller'in PySide6 kancasi varsayilan olarak kurulu TUM
# Qt modullerini (QML/Quick motoru dahil) topluyor. Olculdu: dislamasiz
# onedir cikti 212 MB, dislamayla 118 MB. QML motoru tek basina ~60 MB ve
# uygulamada tek satir QML yok.
#
# QtSvg DISLANMAZ: "Gorsel olarak disa aktar" onu kullanir.
$qtDisla = @(
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickControls2",
    "PySide6.QtQuickTest", "PySide6.QtQuickWidgets", "PySide6.QtQmlFeatures",
    "PySide6.QtLabsStyleKit", "PySide6.QtDesigner", "PySide6.QtUiTools",
    "PySide6.QtHelp", "PySide6.QtTest", "PySide6.QtSql",
    "PySide6.QtConcurrent", "PySide6.QtDBus", "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets", "PySide6.QtPrintSupport"
)
foreach ($m in $qtDisla) { $common += @("--exclude-module", $m) }
# Tema varliklari (gomulu Barlow ttf'leri). theme.py bunlari
# _MEIPASS\webi_inspector\ui\assets\fonts altinda arar; klasor bossa
# uygulama Segoe UI'ya duser ve normal calisir.
$assets = "src\webi_inspector\ui\assets"
if (Test-Path $assets) {
    $common += @("--add-data", ((Resolve-Path $assets).Path + ";webi_inspector/ui/assets"))
    $ttf = @(Get-ChildItem "$assets\fonts\*.ttf" -ErrorAction SilentlyContinue).Count
    Write-Host ("  (tema varliklari dahil ediliyor - {0} ttf)" -f $ttf) -ForegroundColor DarkGray
}

$eksikYardimci = @()
if (Test-Path "$helperOut\CmsDownloader.class") {
    # NOT: --specpath verildiginde goreli --add-data yollari specpath'e gore
    # cozulur ve bulunamaz; bu yuzden MUTLAK yol kullaniyoruz.
    $common += @("--add-data", ((Resolve-Path $helperOut).Path + ";cms_downloader"))
    Write-Host "  (CMS indirici pakete dahil ediliyor)" -ForegroundColor DarkGray
} else {
    $eksikYardimci += "CMS'ten indirme (CmsDownloader)"
}
if (Test-Path "$uniOut\UniverseReader.class") {
    $common += @("--add-data", ((Resolve-Path $uniOut).Path + ";universe_reader"))
    Write-Host "  (Universe okuyucu pakete dahil ediliyor)" -ForegroundColor DarkGray
} else {
    $eksikYardimci += "universe icerigi okuma (UniverseReader)"
}
# NOT: SL SDK jar'lari (70 MB, SAP'ye ait) exe'ye GOMULMEZ; calisma aninda
# tools\slsdk\lib, SL_SDK_LIB ortam degiskeni ya da Ayarlar'dan bulunur.

$built = @()

function Stop-RunningApp {
    Get-Process BI-Inspector -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Sleep -Milliseconds 400
}

# --- 1) Klasor surumu (onedir) - ANTIVIRUS DOSTU, varsayilan ---
# Kendini %TEMP%\_MEIxxxxx altina acmadigi icin SEP/SONAR heuristigini tetiklemez
# ve "Failed to load Python DLL" hatasi olusmaz. Ayrinti: docs\CALISTIRMA.md
if ($Mode -eq "both" -or $Mode -eq "onedir") {
    Write-Host "Klasor surumu (onedir) derleniyor..." -ForegroundColor Cyan
    Stop-RunningApp
    Remove-Item "dist\BI-Inspector" -Recurse -Force -ErrorAction SilentlyContinue
    & python @common --name BI-Inspector --onedir `
        --distpath dist --workpath build\onedir --specpath build\onedir launcher.py
    if ($LASTEXITCODE -ne 0) {
        Write-Host "`nDERLEME BASARISIZ - onedir (exit $LASTEXITCODE)" -ForegroundColor Red
        exit 1
    }
    $onedirExe = "dist\BI-Inspector\BI-Inspector.exe"
    if (-not (Test-Path $onedirExe)) {
        Write-Host "`nDERLEME BASARISIZ: onedir exe olusmadi" -ForegroundColor Red
        exit 1
    }
    $built += $onedirExe

    # Klasorun yaninda tanilama betigi + uyari notu dursun.
    # NEDEN: exe tek basina kopyalanirsa PyInstaller bootloader'i
    # "Failed to load Python DLL ...\_internal\python313.dll" der ve durur;
    # bu hata bizim kodumuzdan ONCE olustugu icin uygulama icinde yakalanamaz.
    # Tek caresi tasimayi hatasiz kilmak: her sey tek ZIP'te gitsin.
    Copy-Item "Tanila.ps1" "dist\BI-Inspector\" -Force -ErrorAction SilentlyContinue
    $oku = @"
BI-Inspector - klasor surumu
================================

ONEMLI: BI-Inspector.exe TEK BASINA KOPYALANMAZ.

Bu exe'nin calismak icin yanindaki _internal klasorune ihtiyaci var
(icinde python313.dll dahil ~1071 dosya). Yalnizca exe'yi baska bir yere
kopyalarsaniz su hatayi alirsiniz:

    Failed to load Python DLL '...\_internal\python313.dll'
    LoadLibrary: The specified module could not be found.

DOGRU TASIMA
  Bu klasorun TAMAMINI kopyalayin, ya da
  BI-Inspector-klasor-surumu.zip dosyasini hedef makinede acin.

CALISTIRMA
  Klasordeki BI-Inspector.exe dosyasina cift tiklayin.

SORUN CIKARSA
  Tanila.ps1 dosyasina sag tiklayip "Run with PowerShell" secin;
  sebebi soyler. Acilis hatalari ayrica su dosyaya yazilir:
  %APPDATA%\WebiRaporAnaliz\son_hata.log
"@
    $oku | Out-File "dist\BI-Inspector\OKU-BENI.txt" -Encoding utf8

    # Tasima icin tek dosya: ZIP
    Write-Host "ZIP paketleniyor..." -ForegroundColor Cyan
    $zip = "dist\BI-Inspector-klasor-surumu.zip"
    Remove-Item $zip -Force -ErrorAction SilentlyContinue
    Compress-Archive -Path "dist\BI-Inspector" -DestinationPath $zip -CompressionLevel Optimal
    if (Test-Path $zip) { $built += $zip }

    # Kurulum paketi: tek dosya tasinir, gercek bir klasore kurar.
    # Baska makineye goturulecek surum BUDUR.
    if (-not $SkipInstaller) {
        Write-Host "Kurulum paketi uretiliyor..." -ForegroundColor Cyan
        & "$here\installer\build_installer.ps1"
        $setup = "dist\BI-Inspector-Kurulum.exe"
        if (Test-Path $setup) { $built += $setup }
        else { Write-Host "UYARI: kurulum paketi uretilemedi." -ForegroundColor Yellow }
    }
}

# --- 2) Tek dosya surumu (onefile) - istege bagli, AV engelleyebilir ---
# Ayni dist\ klasorune ama AYRI ADLA yazar; onedir klasoruyle cakismaz.
if ($Mode -eq "both" -or $Mode -eq "onefile") {
    Write-Host "Tek dosya surumu (onefile) derleniyor..." -ForegroundColor Cyan
    Stop-RunningApp
    Remove-Item "dist\BI-Inspector-tekdosya.exe" -Force -ErrorAction SilentlyContinue
    & python @common --name BI-Inspector-tekdosya --onefile `
        --distpath dist --workpath build\onefile --specpath build\onefile launcher.py
    if ($LASTEXITCODE -ne 0) {
        Write-Host "`nDERLEME BASARISIZ - onefile (exit $LASTEXITCODE)" -ForegroundColor Red
        exit 1
    }
    $onefileExe = "dist\BI-Inspector-tekdosya.exe"
    if (-not (Test-Path $onefileExe)) {
        Write-Host "`nDERLEME BASARISIZ: onefile exe olusmadi" -ForegroundColor Red
        exit 1
    }
    $built += $onefileExe
}

Write-Host ""
Write-Host "Tamamlandi:" -ForegroundColor Green
foreach ($b in $built) {
    $mb = [math]::Round((Get-Item $b).Length / 1MB, 1)
    Write-Host ("  {0}  ({1} MB)" -f $b, $mb) -ForegroundColor Green
}
Write-Host "Tum ciktilar dist\ altinda." -ForegroundColor DarkGray

# Java yardimcilari pakete girmediyse ortaya cikan exe SESSIZCE eksik olur:
# acilir, .wid/.lcmbiar analizi calisir, ama CMS ve universe ozellikleri yoktur.
# Bu uyari olmadan fark edilmesi zor (bkz. docs/DURUM.md "Exe derlemeden once oku").
if ($eksikYardimci.Count -gt 0) {
    Write-Host ""
    Write-Host "==================== DIKKAT: EKSIK DERLEME ====================" -ForegroundColor Yellow
    Write-Host "Bu makinede SAP SDK bulunamadi. Uretilen exe'de SU OZELLIKLER YOK:" -ForegroundColor Yellow
    foreach ($e in $eksikYardimci) { Write-Host ("  - " + $e) -ForegroundColor Yellow }
    Write-Host "Exe yine de acilir ve .wid/.lcmbiar analizi calisir." -ForegroundColor Yellow
    Write-Host "Tam ozellikli exe icin SAP Client Tools kurulu makinede derleyin." -ForegroundColor Yellow
    Write-Host "Bu exe'yi Releases'e YAYIMLAMAYIN - eksik surum 'Latest' olur." -ForegroundColor Yellow
    Write-Host "===============================================================" -ForegroundColor Yellow
}
if ($built -contains "dist\BI-Inspector-Kurulum.exe") {
    Write-Host "Baska makineye goturmek icin: dist\BI-Inspector-Kurulum.exe" -ForegroundColor DarkGray
}
