# "Failed to load Python DLL" hatasinin sebebini bulur.
#
# Kullanim: exe'nin YANINDA calistirin (sag tik > "Run with PowerShell"),
# ya da:  powershell -ExecutionPolicy Bypass -File Tanila.ps1
#
# Hicbir sey degistirmez, yalnizca okur ve rapor eder.

$ErrorActionPreference = "Continue"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$sorunlar = @()

function Yaz($metin, $renk = "Gray") { Write-Host $metin -ForegroundColor $renk }
function Baslik($metin) { Write-Host ""; Write-Host $metin -ForegroundColor Cyan }

Yaz "WebiRaporAnaliz - baslangic tanilamasi" "White"
Yaz ("Klasor: " + $here)

# ---------------------------------------------------------------- 1) Isletim sistemi
Baslik "1) Isletim sistemi"
$os = Get-CimInstance Win32_OperatingSystem
$build = [int]($os.BuildNumber)
Yaz ("  {0}  (build {1}, {2})" -f $os.Caption, $os.BuildNumber, $os.OSArchitecture)
if ($os.OSArchitecture -notlike "*64*") {
    $sorunlar += "Isletim sistemi 64-bit degil. Uygulama 64-bit derlenmistir, bu makinede calismaz."
    Yaz "  HATA: 64-bit degil." "Red"
} elseif ($build -lt 10240) {
    $sorunlar += ("Windows cok eski (build $build). Python 3.13 en az Windows 10 / " +
                  "Server 2016 (build 14393) ister. Cozum: uygulamayi daha yeni bir " +
                  "makineye kurun ya da Python 3.13 destekleyen bir surume gecin.")
    Yaz "  HATA: Python 3.13 icin cok eski." "Red"
} elseif ($build -lt 14393) {
    Yaz "  UYARI: Windows 10 ilk surumleri / Server 2016 oncesi - desteklenmeyebilir." "Yellow"
} else {
    Yaz "  Uygun." "Green"
}

# ---------------------------------------------------------- 2) Dosya butunlugu
Baslik "2) Uygulama dosyalari"
$exe = Join-Path $here "WebiRaporAnaliz.exe"
$internal = Join-Path $here "_internal"
$pyDll = Join-Path $internal "python313.dll"

if (Test-Path $exe) { Yaz "  WebiRaporAnaliz.exe        VAR" "Green" }
else {
    Yaz "  WebiRaporAnaliz.exe        YOK" "Red"
    $sorunlar += "Bu betigi exe'nin bulundugu klasorde calistirin."
}

if (Test-Path $internal) {
    $n = (Get-ChildItem $internal -Recurse -File -ErrorAction SilentlyContinue | Measure-Object).Count
    Yaz ("  _internal klasoru          VAR  ({0} dosya)" -f $n) "Green"
    if ($n -lt 900) {
        $sorunlar += ("_internal klasorunde yalnizca $n dosya var; eksiksiz surumde ~1071 " +
                      "dosya olmali. Kopyalama yarim kalmis. Klasoru silip ZIP'ten yeniden acin.")
        Yaz "  UYARI: dosya sayisi beklenenden az - kopyalama yarim kalmis olabilir." "Yellow"
    }
} else {
    Yaz "  _internal klasoru          YOK" "Red"
    $sorunlar += ("EN OLASI SEBEP: exe tek basina kopyalanmis. Bu surum klasor " +
                  "surumudur; exe'nin YANINDAKI '_internal' klasoru olmadan calismaz. " +
                  "Cozum: WebiRaporAnaliz klasorunun TAMAMINI kopyalayin " +
                  "(ya da WebiRaporAnaliz-klasor-surumu.zip dosyasini sunucuda acin).")
}

if (Test-Path $pyDll) {
    $mb = [math]::Round((Get-Item $pyDll).Length / 1MB, 1)
    Yaz ("  _internal\python313.dll    VAR  ({0} MB)" -f $mb) "Green"
} elseif (Test-Path $internal) {
    Yaz "  _internal\python313.dll    YOK" "Red"
    $sorunlar += ("_internal var ama python313.dll yok. Genellikle ANTIVIRUS silmistir " +
                  "(Symantec/SEP). Kurumsal BT'den bu klasor icin istisna isteyin, " +
                  "ya da kaynaktan calistirin (Calistir.bat).")
}

# ------------------------------------------------- 3) Sistem calisma zamanlari
Baslik "3) Sistem calisma zamanlari"
$ucrt = Join-Path $env:SystemRoot "System32\ucrtbase.dll"
if (Test-Path $ucrt) { Yaz "  ucrtbase.dll (Universal CRT)   VAR" "Green" }
else {
    Yaz "  ucrtbase.dll (Universal CRT)   YOK" "Red"
    $sorunlar += ("Universal C Runtime eksik. Windows Update'ten KB2999226 kurun ya da " +
                  "'Visual C++ 2015-2022 Redistributable (x64)' yukleyin.")
}
foreach ($d in @("VCRUNTIME140.dll", "VCRUNTIME140_1.dll")) {
    $yerel = Join-Path $internal $d
    $sistem = Join-Path $env:SystemRoot "System32\$d"
    if (Test-Path $yerel)       { Yaz ("  {0,-30} VAR (uygulama icinde)" -f $d) "Green" }
    elseif (Test-Path $sistem)  { Yaz ("  {0,-30} VAR (sistemde)" -f $d) "Green" }
    else {
        Yaz ("  {0,-30} YOK" -f $d) "Red"
        $sorunlar += "$d bulunamadi. 'Visual C++ 2015-2022 Redistributable (x64)' yukleyin."
    }
}

# ----------------------------------------- 4) Gercek yukleme denemesi (kesin test)
Baslik "4) python313.dll gercekten yuklenebiliyor mu?"
if (Test-Path $pyDll) {
    Add-Type -Namespace Native -Name Loader -MemberDefinition @"
[System.Runtime.InteropServices.DllImport("kernel32.dll", SetLastError=true, CharSet=System.Runtime.InteropServices.CharSet.Unicode)]
public static extern System.IntPtr LoadLibraryEx(string path, System.IntPtr h, uint flags);
"@
    # 0x1100 = LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS
    $h = [Native.Loader]::LoadLibraryEx($pyDll, [IntPtr]::Zero, 0x1100)
    if ($h -ne [IntPtr]::Zero) {
        Yaz "  Yuklendi - DLL'in kendisinde sorun yok." "Green"
    } else {
        $code = [System.Runtime.InteropServices.Marshal]::GetLastWin32Error()
        $msg = (New-Object System.ComponentModel.Win32Exception($code)).Message
        Yaz ("  Yuklenemedi. Win32 hata {0}: {1}" -f $code, $msg) "Red"
        if ($code -eq 126) {
            $sorunlar += ("python313.dll var ama BAGIMLILIKLARINDAN biri eksik (hata 126). " +
                          "Genellikle Visual C++ 2015-2022 Redistributable (x64) ya da " +
                          "Universal CRT eksiktir.")
        } elseif ($code -eq 193) {
            $sorunlar += "python313.dll 64-bit; bu makine ya da PowerShell 32-bit (hata 193)."
        } else {
            $sorunlar += "python313.dll yuklenemedi (Win32 hata $code): $msg"
        }
    }
} else {
    Yaz "  Atlandi (dosya yok)." "DarkGray"
}

# ------------------------------------------------------------------ 5) Sonuc
Baslik "SONUC"
if ($sorunlar.Count -eq 0) {
    Yaz "  Engelleyici bir sorun bulunamadi." "Green"
    Yaz "  Uygulama yine acilmiyorsa %APPDATA%\WebiRaporAnaliz\son_hata.log dosyasina bakin."
} else {
    $i = 1
    foreach ($s in $sorunlar) {
        Write-Host ""
        Write-Host ("  {0}) {1}" -f $i, $s) -ForegroundColor Yellow
        $i++
    }
}
Write-Host ""
Read-Host "Kapatmak icin Enter"
