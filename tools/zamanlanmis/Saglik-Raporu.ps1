# Gecelik lineage/sağlık işi — Görev Zamanlayıcı'dan çalıştırılmak üzere.
#
#   .\Saglik-Raporu.ps1 -Kaynak "D:\arsiv" -Depo "\\sunucu\bi\lineage.db" `
#                       -Cikti "\\sunucu\bi\raporlar"
#
# Ne yapar:
#   1. Kaynağı çözümler ve ortak depoya TARİHLİ bir anlık görüntü yazar
#   2. Bir öncekiyle karşılaştırır — var olan raporları etkileyen değişiklik var mı?
#   3. Universe kalite denetimini çalıştırır
#   4. Tam lineage+denetim raporunu Excel olarak yazar
#   5. Tek sayfalık özeti metin dosyasına koyar
#
# ÇIKIŞ KODU bir kapıdır; Görev Zamanlayıcı bunu görür:
#   0 = sorun yok · 1 = çalıştırma hatası · 2 = DİKKAT GEREKTİREN BULGU VAR
#
# Kurulum ve e-posta bağlama: bu klasördeki README.md

param(
    [Parameter(Mandatory = $true)][string]$Kaynak,
    [Parameter(Mandatory = $true)][string]$Depo,
    [string]$Cikti = ".",
    [string]$Etiket = "",
    # Arayüzsüz sunucuda python yolu farklı olabilir
    [string]$Python = "python"
)

$ErrorActionPreference = "Continue"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$src  = Resolve-Path (Join-Path $here "..\..\src") -ErrorAction SilentlyContinue
if ($src) { $env:PYTHONPATH = $src }
$env:PYTHONIOENCODING = "utf-8"

if (-not $Etiket) { $Etiket = "otomatik-" + (Get-Date -Format "yyyy-MM-dd") }
if (-not (Test-Path $Cikti)) { New-Item -ItemType Directory -Force $Cikti | Out-Null }

$damga  = Get-Date -Format "yyyyMMdd-HHmm"
$xlsx   = Join-Path $Cikti "lineage-denetim-$damga.xlsx"
$ozetTxt = Join-Path $Cikti "ozet-$damga.txt"
$ozet   = New-Object System.Collections.Generic.List[string]

function Ekle($satir) { $ozet.Add($satir); Write-Host $satir }

Ekle "WebI Rapor Analiz - gecelik saglik isi"
Ekle ("Tarih  : " + (Get-Date -Format "yyyy-MM-dd HH:mm"))
Ekle ("Kaynak : " + $Kaynak)
Ekle ("Depo   : " + $Depo)
Ekle ""

# --- 1) Anlik goruntuyu depoya yaz ---
$k = & $Python -m webi_inspector.cli kaydet $Kaynak --depo $Depo --etiket $Etiket
if ($LASTEXITCODE -ne 0) {
    Ekle "HATA: analiz/kaydetme basarisiz."
    $ozet | Out-File $ozetTxt -Encoding utf8
    exit 1
}
$k | ForEach-Object { Ekle $_ }
Ekle ""

# --- 2) Bir oncekiyle karsilastir ---
# Depoda tek goruntu varsa karsilastirilacak bir sey yoktur; bu hata degildir.
$bulgu = $false
$fark = & $Python -m webi_inspector.cli fark son sondan-1 --depo $Depo 2>&1
$farkKod = $LASTEXITCODE
if ($farkKod -eq 2) {
    $bulgu = $true
    Ekle "DIKKAT - bir oncekine gore VAR OLAN RAPORLARI ETKILEYEN degisiklik var:"
    $fark | ForEach-Object { Ekle ("  " + $_) }
} elseif ($farkKod -eq 0) {
    Ekle "Bir oncekine gore riskli degisiklik yok."
    $fark | Select-Object -First 1 | ForEach-Object { Ekle ("  " + $_) }
} else {
    Ekle "Karsilastirma yapilamadi (ilk calistirma olabilir)."
}
Ekle ""

# --- 3) Kalite denetimi + 4) tam rapor ---
$den = & $Python -m webi_inspector.cli denetim $Kaynak --yalniz-yuksek --rapor $xlsx 2>&1
if ($LASTEXITCODE -eq 2) {
    $bulgu = $true
    Ekle "DIKKAT - yuksek onemli kalite bulgusu var:"
} else {
    Ekle "Yuksek onemli kalite bulgusu yok."
}
$den | Select-Object -First 25 | ForEach-Object { Ekle ("  " + $_) }
Ekle ""
if (Test-Path $xlsx) { Ekle ("Tam rapor: " + $xlsx) }

$ozet | Out-File $ozetTxt -Encoding utf8
Ekle ("Ozet     : " + $ozetTxt)

if ($bulgu) { exit 2 }
exit 0
