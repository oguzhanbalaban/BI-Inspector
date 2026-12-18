# Uygulamayı kaynaktan çalıştırır (exe üretmeden).
#   > .\run.ps1
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$env:PYTHONPATH = Join-Path $here "src"
python -m webi_inspector
