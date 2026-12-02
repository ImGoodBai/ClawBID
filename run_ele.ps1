# AI Bidding Document Generator - Electron Dev Mode Launcher
# Encoding setup
chcp 65001 | Out-Null
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Write-Host "=========================================" -ForegroundColor Cyan
Write-Host "  AI Bidding Generator - Electron Dev" -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan
Write-Host ""

# Check required files
if (-not (Test-Path "package.json")) {
    Write-Host "[ERROR] package.json not found" -ForegroundColor Red
    pause
    exit 1
}

# Check node_modules
if (-not (Test-Path "node_modules")) {
    Write-Host "[INSTALL] Installing dependencies..." -ForegroundColor Yellow
    npm install --no-bin-links --legacy-peer-deps
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[ERROR] Dependency installation failed" -ForegroundColor Red
        pause
        exit 1
    }
    Write-Host "[OK] Dependencies installed" -ForegroundColor Green
    Write-Host ""
}

# Check and cleanup port occupation
Write-Host "[CHECK] Checking port occupation..." -ForegroundColor Yellow

$ports = @(8000, 8012, 9999)
$portNames = @{
    8000 = "Python Backend"
    8012 = "Electron HTTP"
    9999 = "Mermaid Service"
}

foreach ($port in $ports) {
    $connections = netstat -ano | Select-String ":$port\s" | Select-String "LISTENING"
    if ($connections) {
        $pidMatch = $connections -match '\s+(\d+)$'
        if ($pidMatch -and $matches -and $matches[1]) {
            $processId = $matches[1]
            $processName = (Get-Process -Id $processId -ErrorAction SilentlyContinue).ProcessName

            Write-Host "[WARN] Port $port ($($portNames[$port])) is occupied" -ForegroundColor Yellow
            Write-Host "       Process: $processName (PID: $processId)" -ForegroundColor Gray

            $response = Read-Host "Kill this process? (Y/N)"
            if ($response -eq 'Y' -or $response -eq 'y') {
                taskkill /F /PID $processId 2>&1 | Out-Null
                Start-Sleep -Seconds 1
                Write-Host "[OK] Process killed" -ForegroundColor Green
            }
        }
    }
}

Write-Host ""

# Start dev mode
Write-Host "[START] Launching Electron dev mode..." -ForegroundColor Green
Write-Host ""
Write-Host "[INFO] Tips:" -ForegroundColor Cyan
Write-Host "       - Python backend: http://localhost:8000" -ForegroundColor Gray
Write-Host "       - Mermaid service: http://localhost:9999" -ForegroundColor Gray
Write-Host "       - Electron window will open automatically" -ForegroundColor Gray
Write-Host "       - Press Ctrl+C to stop services" -ForegroundColor Gray
Write-Host ""
Write-Host "=========================================" -ForegroundColor Cyan
Write-Host ""

# Launch dev service
npm run dev
