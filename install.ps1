# ShopToReel installer (Windows): checks Python 3.12 and FFmpeg, installs the app's packages and puts a
# shortcut on the desktop. Run it once from this folder:   powershell -ExecutionPolicy Bypass -File .\install.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Test-Cmd($name) { [bool](Get-Command $name -ErrorAction SilentlyContinue) }
function Ask($q) { (Read-Host "$q [Y/n]") -notmatch '^(n|no)$' }

Write-Host "`n== ShopToReel setup ==`n" -ForegroundColor Magenta

# 1. Python 3.12
$hasPy = $false
if (Test-Cmd py) { & py -3.12 -c "import sys" 2>$null; $hasPy = ($LASTEXITCODE -eq 0) }
if (-not $hasPy) {
    Write-Host "Python 3.12 was not found." -ForegroundColor Yellow
    if ((Test-Cmd winget) -and (Ask "Install Python 3.12 with winget now?")) {
        winget install --id Python.Python.3.12 -e --accept-package-agreements --accept-source-agreements
        $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
    } else {
        Write-Host "Install Python 3.12 from https://www.python.org/downloads/ and run this script again." -ForegroundColor Red
        exit 1
    }
}
Write-Host "[ok] Python 3.12" -ForegroundColor Green

# 2. FFmpeg (joins and finishes the reel clips)
$hasFfmpeg = (Test-Cmd ffmpeg) -or (Test-Path "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\Gyan.FFmpeg*")
if (-not $hasFfmpeg) {
    Write-Host "FFmpeg was not found (needed to edit reels)." -ForegroundColor Yellow
    if ((Test-Cmd winget) -and (Ask "Install FFmpeg with winget now?")) {
        winget install --id Gyan.FFmpeg -e --accept-package-agreements --accept-source-agreements
    } else {
        Write-Host "Reels won't work until FFmpeg is installed (https://www.gyan.dev/ffmpeg/builds/)." -ForegroundColor Yellow
    }
} else { Write-Host "[ok] FFmpeg" -ForegroundColor Green }

# 3. Microsoft Edge draws the text overlays (it ships with Windows)
if (-not (Test-Path "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe") -and
    -not (Test-Path "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe")) {
    Write-Host "Microsoft Edge was not found: post and reel overlays need it." -ForegroundColor Yellow
} else { Write-Host "[ok] Microsoft Edge" -ForegroundColor Green }

# 4. The app's own Python environment
if (-not (Test-Path .venv)) {
    Write-Host "Creating the app's Python environment…"
    py -3.12 -m venv .venv
}
Write-Host "Installing packages (a minute or two the first time)…"
.\.venv\Scripts\python.exe -m pip install -q --upgrade pip
.\.venv\Scripts\python.exe -m pip install -q -r requirements.txt
Write-Host "[ok] Packages" -ForegroundColor Green

# 5. Desktop shortcut
$desktop = [Environment]::GetFolderPath("Desktop")
$lnk = Join-Path $desktop "ShopToReel.lnk"
$sh = New-Object -ComObject WScript.Shell
$s = $sh.CreateShortcut($lnk)
$s.TargetPath = "powershell.exe"
$s.Arguments = "-ExecutionPolicy Bypass -NoExit -File `"$PSScriptRoot\start.ps1`""
$s.WorkingDirectory = $PSScriptRoot
$s.Description = "ShopToReel: posts and reels from product links"
$s.Save()
Write-Host "[ok] Desktop shortcut: ShopToReel" -ForegroundColor Green

Write-Host "`nDone. Start it from the desktop shortcut (or .\start.ps1)." -ForegroundColor Magenta
Write-Host "The first time, a setup wizard in the browser connects your Modal account and downloads the AI models.`n"
if (Ask "Start ShopToReel now?") { & "$PSScriptRoot\start.ps1" }
