@echo off
REM ============================================================
REM  WebI Rapor Analiz - kaynaktan calistirici (cift tiklayin)
REM
REM  Bu yol PyInstaller exe'si kullanmaz; dogrudan kurulu Python
REM  ile calisir. Antivirus (Symantec) exe'yi engelledigi
REM  durumlarda en guvenilir secenektir.
REM ============================================================
setlocal
cd /d "%~dp0"

REM Python'u bul
set "PY="
where py >nul 2>&1 && set "PY=py"
if not defined PY ( where python >nul 2>&1 && set "PY=python" )
if not defined PY (
    echo.
    echo HATA: Python bulunamadi. Kurulum: https://www.python.org/downloads/
    echo.
    pause
    exit /b 1
)

REM Bagimlilik (yalniz Excel disa aktarma icin) - eksikse sessizce kur
%PY% -c "import openpyxl" >nul 2>&1 || (
    echo openpyxl kuruluyor...
    %PY% -m pip install --quiet openpyxl
)

set "PYTHONPATH=%~dp0src"
echo Uygulama baslatiliyor...
%PY% -m webi_inspector
if errorlevel 1 (
    echo.
    echo Uygulama hata ile kapandi. Yukaridaki mesaji paylasin.
    pause
)
endlocal
