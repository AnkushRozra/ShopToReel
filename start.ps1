# Starts ShopToReel at http://127.0.0.1:8000  (first run: creates .venv and installs packages)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path .venv)) {
    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -q --upgrade pip
    .\.venv\Scripts\pip.exe install -q -r requirements.txt
}
$env:PYTHONUTF8 = "1"
Start-Process "http://127.0.0.1:8000"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
