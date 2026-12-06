# ==============================================================================
# SmartPark — One-Click Automated Startup Script (Windows PowerShell)
# SAFE STARTUP: Runs non-destructive migrations and preserves all existing data.
# ==============================================================================

Write-Host "==============================================================" -ForegroundColor Cyan
Write-Host "   Smart Parking Management System (SmartPark) Startup        " -ForegroundColor Yellow
Write-Host "==============================================================" -ForegroundColor Cyan

$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectDir

# 1. Check Virtual Environment
$VenvPython = Join-Path $ProjectDir "venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "[1/4] Virtual environment not found. Creating venv..." -ForegroundColor Yellow
    python -m venv venv
    & "$ProjectDir\venv\Scripts\pip.exe" install -r backend\requirements.txt
} else {
    Write-Host "[1/4] Python virtual environment verified." -ForegroundColor Green
}

# 2. Apply Safe Migrations (Non-Destructive) & Seed Defaults
Write-Host "[2/4] Verifying and applying safe database migrations (smartpark_db)..." -ForegroundColor Cyan
& $VenvPython backend\database\migration_runner.py smartpark_db
if ($LASTEXITCODE -ne 0) {
    Write-Host "[ERROR] Database migration failed with exit code $LASTEXITCODE. Startup halted to prevent data corruption." -ForegroundColor Red
    exit $LASTEXITCODE
}

& $VenvPython backend\database\seed.py smartpark_db
if ($LASTEXITCODE -ne 0) {
    Write-Host "[ERROR] Database seeding failed with exit code $LASTEXITCODE. Startup halted." -ForegroundColor Red
    exit $LASTEXITCODE
}

# 3. Check / Start Server
Write-Host "[3/4] Starting Flask backend server on http://127.0.0.1:5000 ..." -ForegroundColor Cyan
Write-Host "Default Demo Credentials:" -ForegroundColor Yellow
Write-Host "  Admin: admin@smartpark.com / Admin@SmartPark2026" -ForegroundColor White
Write-Host "  Staff: staff@smartpark.com / Staff@SmartPark2026" -ForegroundColor White
Write-Host "  Customer: Register new or sign in from portal" -ForegroundColor White
Write-Host "==============================================================" -ForegroundColor Cyan

# 4. Open Default Web Browser
Start-Process "http://127.0.0.1:5000"

# Run Flask App
& $VenvPython backend\app.py
