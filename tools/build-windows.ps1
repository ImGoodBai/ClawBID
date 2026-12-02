# Windows build entry for local and GitHub Actions usage.

param(
    [switch]$SkipClean,
    [switch]$SkipDependencyInstall,
    [switch]$SkipApiTests
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

function Write-Info($Message) {
    Write-Host "[INFO] $Message" -ForegroundColor Cyan
}

function Write-Success($Message) {
    Write-Host "[OK] $Message" -ForegroundColor Green
}

function Fail-Step($Message) {
    Write-Host "[ERROR] $Message" -ForegroundColor Red
    exit 1
}

function Assert-Command($Name) {
    if (-not (Get-Command -Name $Name -ErrorAction SilentlyContinue)) {
        Fail-Step "Required command not found: $Name"
    }
}

function Resolve-PreferredCommand($PrimaryName, $FallbackName) {
    $primary = Get-Command -Name $PrimaryName -ErrorAction SilentlyContinue
    if ($primary) {
        return $primary.Source
    }

    $fallback = Get-Command -Name $FallbackName -ErrorAction SilentlyContinue
    if ($fallback) {
        return $fallback.Source
    }

    Fail-Step "Required command not found: $PrimaryName or $FallbackName"
}

function Remove-PathIfExists($PathValue) {
    if (Test-Path $PathValue) {
        Write-Info "Removing $PathValue"
        Remove-Item -Recurse -Force $PathValue
    }
}

function Invoke-NativeCommandNoStderrFail($CommandPath, $Arguments) {
    $hadNativePreference = Test-Path variable:global:PSNativeCommandUseErrorActionPreference
    if ($hadNativePreference) {
        $previousPreference = $global:PSNativeCommandUseErrorActionPreference
    }
    $global:PSNativeCommandUseErrorActionPreference = $false
    try {
        & $CommandPath @Arguments
    } finally {
        if ($hadNativePreference) {
            $global:PSNativeCommandUseErrorActionPreference = $previousPreference
        } else {
            Remove-Variable -Name PSNativeCommandUseErrorActionPreference -Scope Global -ErrorAction SilentlyContinue
        }
    }
}

function Download-File($Url, $OutputPath) {
    $curlCmd = Get-Command -Name "curl.exe" -ErrorAction SilentlyContinue
    if ($curlCmd) {
        & $curlCmd.Source -L --fail --retry 3 --output $OutputPath $Url
        if ($LASTEXITCODE -eq 0 -and (Test-Path $OutputPath)) {
            return
        }
    }

    Invoke-WebRequest -Uri $Url -OutFile $OutputPath
}

function Get-PythonJsonValue($ConfigPath, [string[]]$PathSegments, $Default = $null) {
    $script = @'
import json
import pathlib
import sys

config_path = pathlib.Path(sys.argv[1])
segments = sys.argv[2].split('.') if sys.argv[2] else []
default_value = sys.argv[3]

value = json.loads(config_path.read_text(encoding='utf-8'))
for segment in segments:
    if not isinstance(value, dict) or segment not in value:
        print(default_value)
        sys.exit(0)
    value = value[segment]

if value is None:
    print(default_value)
else:
    print(value)
'@

    $segmentPath = [string]::Join('.', $PathSegments)
    $defaultArg = if ($null -eq $Default) { "" } else { [string]$Default }
    $output = python -c $script $ConfigPath $segmentPath $defaultArg
    if ($LASTEXITCODE -ne 0) {
        Fail-Step "Failed to read config value: $segmentPath"
    }
    return ($output | Select-Object -Last 1).Trim()
}

# A current Chromium executable must be explicitly configured by the user for
# optional Mermaid rendering. Never download an obsolete pinned browser here.

Write-Host ""
Write-Host "============================================" -ForegroundColor Yellow
Write-Host "  AI标书生成器 Windows Build" -ForegroundColor Yellow
Write-Host "============================================" -ForegroundColor Yellow
Write-Host ""

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

Assert-Command "node"
Assert-Command "python"

$nodeCmd = Resolve-PreferredCommand "node.exe" "node"
$npmCmd = Resolve-PreferredCommand "npm.cmd" "npm"
$electronBuilderCli = Join-Path $repoRoot "node_modules\electron-builder\cli.js"

Write-Info "Repository root: $repoRoot"
Write-Info "Node.js: $(& $nodeCmd -v)"
Write-Info "npm: $(& $npmCmd -v)"
Write-Info "Python: $(python --version 2>&1)"

if (-not $SkipClean) {
    Write-Info "Cleaning previous build artifacts"
    Remove-PathIfExists "dist"
    Remove-PathIfExists "build"
    Remove-PathIfExists "build-artifacts"
} else {
    Write-Info "Skipping clean step"
}

if (-not $SkipDependencyInstall) {
    Write-Info "Installing Node.js dependencies with npm ci"
    Invoke-NativeCommandNoStderrFail $npmCmd @("ci")
    if ($LASTEXITCODE -ne 0) {
        Fail-Step "npm ci failed"
    }

    Write-Info "Installing Python dependencies"
    python -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) {
        Fail-Step "pip upgrade failed"
    }

    python -m pip install -r requirements-desktop.txt
    if ($LASTEXITCODE -ne 0) {
        Fail-Step "pip install -r requirements-desktop.txt failed"
    }
} else {
    Write-Info "Skipping dependency installation"
}

if (-not (Test-Path $electronBuilderCli)) {
    if ($SkipDependencyInstall) {
        Fail-Step "electron-builder CLI missing: $electronBuilderCli. Install Node.js dependencies or rerun without -SkipDependencyInstall."
    }

    Fail-Step "electron-builder CLI missing after dependency installation: $electronBuilderCli"
}

if (-not $SkipApiTests) {
    Write-Info "Running API smoke tests"
    python tests/run_api_smoke.py
    if ($LASTEXITCODE -ne 0) {
        Fail-Step "API smoke tests failed"
    }
} else {
    Write-Info "Skipping API smoke tests"
}

$configPath = Join-Path $repoRoot "config\config.json"
$sanitizedConfigPath = Join-Path ([System.IO.Path]::GetTempPath()) ("aibid2-release-config-" + [System.Guid]::NewGuid().ToString() + ".json")
$configBackupPath = Join-Path ([System.IO.Path]::GetTempPath()) ("aibid2-config-backup-" + [System.Guid]::NewGuid().ToString() + ".json")
$backendExePath = Join-Path $repoRoot "build-artifacts\backend\aibid2-backend\aibid2-backend.exe"
$packagedSkillPath = Join-Path $repoRoot "build-artifacts\backend\aibid2-backend\_internal\skills\aibid-project-orchestrator\SKILL.md"
$packagedLandingPath = Join-Path $repoRoot "build-artifacts\backend\aibid2-backend\_internal\site\landing\index.html"

Copy-Item $configPath $configBackupPath -Force
Write-Info "Optional Mermaid renderer: configure a current Chromium executable separately"
Write-Info "Preparing sanitized release config"
python scripts/prepare_release_config.py --input $configPath --output $sanitizedConfigPath
if ($LASTEXITCODE -ne 0) {
    Fail-Step "Release config sanitization failed"
}

try {
    Copy-Item $sanitizedConfigPath $configPath -Force

    Write-Info "Building Python backend with PyInstaller"
    python -m PyInstaller aibid2-backend.spec `
        --clean `
        --noconfirm `
        --distpath build-artifacts/backend `
        --workpath build-artifacts/pyinstaller/build
    if ($LASTEXITCODE -ne 0) {
        Fail-Step "PyInstaller build failed"
    }

    if (-not (Test-Path $backendExePath)) {
        Fail-Step "Backend executable missing: $backendExePath"
    }
    if (-not (Test-Path $packagedSkillPath)) {
        Fail-Step "Packaged Agent skill missing from backend build: $packagedSkillPath"
    }
    if (-not (Test-Path $packagedLandingPath)) {
        Fail-Step "Packaged landing assets missing from backend build: $packagedLandingPath"
    }
    Write-Success "Backend build completed"

    $env:CSC_IDENTITY_AUTO_DISCOVERY = "false"

    Write-Info "Building Windows NSIS installer"
    & $nodeCmd $electronBuilderCli --win nsis --x64 --publish never 2>&1
    if ($LASTEXITCODE -ne 0) {
        Fail-Step "electron-builder failed"
    }
} finally {
    if (Test-Path $configBackupPath) {
        Copy-Item $configBackupPath $configPath -Force
        Remove-Item $configBackupPath -Force
    }
    if (Test-Path $sanitizedConfigPath) {
        Remove-Item $sanitizedConfigPath -Force
    }
}

$installers = Get-ChildItem -Path "dist" -Filter *.exe -ErrorAction SilentlyContinue
if (-not $installers) {
    Fail-Step "No Windows installer generated under dist/"
}

Write-Host ""
Write-Success "Build finished"
$installers | ForEach-Object {
    $sizeMb = [math]::Round($_.Length / 1MB, 2)
    Write-Host "  - $($_.Name) (${sizeMb} MB)" -ForegroundColor White
}
