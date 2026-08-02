# BrainMarks Windows Installer Script
$ErrorActionPreference = "Stop"

Write-Host "=== BrainMarks Windows Installer ===" -ForegroundColor Cyan

# 1. Check for uv and install if missing
$uvPath = Get-Command uv -ErrorAction SilentlyContinue
if (-not $uvPath) {
    Write-Host "uv is not installed. Installing uv..." -ForegroundColor Yellow
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path += ";$env:USERPROFILE\.local\bin;$env:USERPROFILE\.cargo\bin"
}

# 2. Build webapp frontend if in source repository
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
if (Test-Path "$ScriptDir\webapp\package.json") {
    $npmPath = Get-Command npm -ErrorAction SilentlyContinue
    if ($npmPath) {
        Write-Host "Building webapp UI..." -ForegroundColor Yellow
        Push-Location "$ScriptDir\webapp"
        try {
            npm ci --silent
            npm run build
        } finally {
            Pop-Location
        }
        New-Item -ItemType Directory -Force -Path "$ScriptDir\backend\brainmarks\static" | Out-Null
        Copy-Item -Recurse -Force "$ScriptDir\webapp\dist\*" "$ScriptDir\backend\brainmarks\static\"
    }
}

# 3. Install BrainMarks CLI via uv tool install
if (Test-Path "$ScriptDir\pyproject.toml") {
    Write-Host "Installing BrainMarks CLI from local directory..." -ForegroundColor Yellow
    uv tool install "$ScriptDir" --force
} else {
    Write-Host "Installing BrainMarks CLI..." -ForegroundColor Yellow
    uv tool install brainmarks --force
}

$BrainmarksBin = "$env:USERPROFILE\.local\bin\brainmarks.exe"
if (-not (Test-Path $BrainmarksBin)) {
    $BrainmarksBin = "brainmarks.exe"
}

# 4. Setup Windows Startup Folder Shortcut for Autostart
try {
    $StartupDir = [System.IO.Path]::Combine($env:APPDATA, "Microsoft\Windows\Start Menu\Programs\Startup")
    if (Test-Path $StartupDir) {
        $WshShell = New-Object -ComObject WScript.Shell
        $Shortcut = $WshShell.CreateShortcut("$StartupDir\BrainMarks.lnk")
        $Shortcut.TargetPath = $BrainmarksBin
        $Shortcut.Arguments = "start --no-open"
        $Shortcut.WindowStyle = 7 # Minimized
        $Shortcut.Description = "BrainMarks Background Service"
        $Shortcut.Save()
        Write-Host "Autostart configured via Windows Startup folder shortcut." -ForegroundColor Green
    }
} catch {
    Write-Host "Notice: Could not create Startup shortcut ($($_))." -ForegroundColor DarkGray
}

# 5. Fetch Token & Print Banner
$TokenOutput = & $BrainmarksBin token show 2>$null
if (-not $TokenOutput) {
    $TokenOutput = "Access Token: (run 'brainmarks token show' to view)"
}

Write-Host ""
Write-Host "=======================================================" -ForegroundColor Green
Write-Host "  BrainMarks Installed Successfully!" -ForegroundColor Green
Write-Host "=======================================================" -ForegroundColor Green
Write-Host "  Webapp URL:           http://127.0.0.1:8008" -ForegroundColor White
Write-Host "  Chrome Extension:     https://chromewebstore.google.com/detail/brainmarks" -ForegroundColor White
Write-Host "  Firefox Extension:    https://addons.mozilla.org/firefox/addon/brainmarks" -ForegroundColor White
Write-Host "  $TokenOutput" -ForegroundColor White
Write-Host "=======================================================" -ForegroundColor Green
Write-Host "Run 'brainmarks start' anytime to open BrainMarks in your browser." -ForegroundColor Gray
