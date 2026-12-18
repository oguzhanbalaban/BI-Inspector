# Tek dosyalik kurulum paketi uretir: dist\BI-Inspector-Kurulum.exe
#
# Uygulamanin klasor surumu ZIP olarak setup_main.py'nin icine gomulur
# (PyInstaller --add-data). Kurulum exe'si calisinca bu ZIP'i gercek bir
# klasore acar ve kisayollari olusturur.
#
# NEDEN: onedir tasinirken bolunuyor (_internal unutuluyor), onefile ise her
# acilista temp'e aciliyor ve antivirus python313.dll'i silebiliyor. Kurulum
# paketi ikisinin de iyi yanini aliyor: tasinan tek dosya, calisan gercek klasor.
#
# build.ps1 bunu otomatik cagirir.
$ErrorActionPreference = "Continue"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $here
Set-Location $root

$zip = "dist\BI-Inspector-klasor-surumu.zip"
$out = "dist\BI-Inspector-Kurulum.exe"
if (-not (Test-Path $zip)) {
    Write-Host "Once klasor surumu + ZIP uretilmeli (.\build.ps1)." -ForegroundColor Red
    exit 1
}

# PyInstaller ZIP'i "payload.zip" adiyla gomsun (setup_main.py bu adi bekler)
#
# NEDEN TEMP DEGIL: $env:TEMP burada 8.3 kisa ad olarak geliyor
# (C:\Users\KULLAN~1\...). Copy-Item bunu kabul ediyor ama Remove-Item
# "An object at the specified path ... does not exist" ile dusup 12 MB'lik
# gecici dosyayi geride birakiyordu. Depo icindeki build klasoru hem uzun yol
# hem de --clean'in sildigi workpath'in (build\installer) disinda.
# MUTLAK yol sart: PyInstaller --add-data'yi cwd'ye degil --specpath'e gore
# cozuyor (build\installer). Goreli verilince orada arayip bulamiyordu.
$payDir = Join-Path $root "build\installer-payload"
New-Item -ItemType Directory -Force $payDir | Out-Null
$payload = Join-Path $payDir "payload.zip"
Copy-Item $zip $payload -Force

Get-Process BI-Inspector-Kurulum -ErrorAction SilentlyContinue | Stop-Process -Force
Remove-Item $out -Force -ErrorAction SilentlyContinue

& python installer\surum_bilgisi.py "build\surum-bilgisi-kurulum.txt" "BI-Inspector" "BI-Inspector-Kurulum.exe"
if ($LASTEXITCODE -ne 0) { Write-Host "Surum bilgisi uretilemedi." -ForegroundColor Red; exit 1 }
$surumDosyasi = (Resolve-Path "build\surum-bilgisi-kurulum.txt").Path

& python -m PyInstaller --noconfirm --clean --windowed --onefile `
    --name "BI-Inspector-Kurulum" `
    --version-file "$surumDosyasi" `
    --add-data "$payload;." `
    --distpath dist --workpath build\installer --specpath build\installer `
    "installer\setup_main.py"
$rc = $LASTEXITCODE
Remove-Item $payload -Force -ErrorAction SilentlyContinue
if ($rc -ne 0 -or -not (Test-Path $out)) {
    Write-Host "Kurulum paketi uretilemedi (exit $rc)." -ForegroundColor Red
    exit 1
}
$mb = [math]::Round((Get-Item $out).Length / 1MB, 1)
Write-Host ("  {0}  ({1} MB)" -f $out, $mb) -ForegroundColor Green
