# BrainMarks Thin Windows Installer Script
$ErrorActionPreference = "Stop"

Write-Host "=== BrainMarks Thin Windows Installer ===" -ForegroundColor Cyan

# 1. Check for uv and install if missing
$uvPath = Get-Command uv -ErrorAction SilentlyContinue
if (-not $uvPath) {
    Write-Host "uv is not installed. Installing uv..." -ForegroundColor Yellow
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path += ";$env:USERPROFILE\.local\bin;$env:USERPROFILE\.cargo\bin"
}

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$InstallTarget = $ScriptDir

# 2. Pre-PyPI non-repo handling: shallow clone to temp dir and build webapp UI
if (-not (Test-Path "$ScriptDir\pyproject.toml")) {
    $TmpCloneDir = [System.IO.Path]::Combine([System.IO.Path]::GetTempPath(), [System.IO.Path]::GetRandomFileName())
    Write-Host "Cloning BrainMarks repository for build..." -ForegroundColor Yellow
    git clone --depth 1 https://github.com/Akshxdev/BrainMarks.git $TmpCloneDir
    $InstallTarget = $TmpCloneDir
}

if (Test-Path "$InstallTarget\webapp\package.json") {
    $npmPath = Get-Command npm -ErrorAction SilentlyContinue
    if ($npmPath) {
        Write-Host "Building webapp UI static assets..." -ForegroundColor Yellow
        Push-Location "$InstallTarget\webapp"
        try {
            npm ci --silent
            npm run build
        } finally {
            Pop-Location
        }
        New-Item -ItemType Directory -Force -Path "$InstallTarget\backend\brainmarks\static" | Out-Null
        Copy-Item -Recurse -Force "$InstallTarget\webapp\dist\*" "$InstallTarget\backend\brainmarks\static\"
    }
}

# 3. Install BrainMarks CLI via uv tool install
Write-Host "Installing BrainMarks CLI..." -ForegroundColor Yellow
uv tool install "$InstallTarget" --force

$BrainmarksBin = "$env:USERPROFILE\.local\bin\brainmarks.exe"
if (-not (Test-Path $BrainmarksBin)) {
    $BrainmarksBin = "brainmarks.exe"
}

# 4. Hand off configuration, autostart, and banner display to CLI
& $BrainmarksBin setup --yes
