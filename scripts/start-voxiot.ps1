<#
.SYNOPSIS
    Starts the VoxIoT Docker stack (Postgres/pgvector, Go Gateway, LlamaIndex AI Engine, Next.js Dashboard)
    and attaches the native Windows Laptop Audio & ESP32 USB Serial Bridge.
#>
param(
    [switch]$SkipDocker,
    [switch]$NoAudio,
    [switch]$NoEsp32
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $RepoRoot

Write-Host "=== VoxIoT Launcher ===" -ForegroundColor Cyan

# 1. Ensure .env exists
if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "[INFO] Created .env from .env.example — add your STT_API_KEY, LLM_API_KEY, and TTS_API_KEY anytime." -ForegroundColor Yellow
}

# 2. Launch containerized server stack via Docker Compose
if (-not $SkipDocker) {
    Write-Host "[1/2] Starting Docker Compose stack (postgres, gateway, ai-engine, frontend)..." -ForegroundColor Green
    docker info 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[ERROR] Docker Desktop engine is not running. Please start Docker Desktop and re-run this script (or pass -SkipDocker)." -ForegroundColor Red
        exit 1
    }
    docker compose up --build -d
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host "  -> Gateway Health: http://localhost:8080/health" -ForegroundColor Cyan
    Write-Host "  -> AI Engine:      http://localhost:8000/health" -ForegroundColor Cyan
    Write-Host "  -> Dashboard UI:   http://localhost:3000" -ForegroundColor Cyan
}

# 3. Launch native Windows Laptop Mic/Speaker VAD + ESP32 Serial Bridge
Write-Host "[2/2] Starting native Laptop Audio & ESP32 Serial Bridge..." -ForegroundColor Green
Set-Location (Join-Path $RepoRoot "edge\laptop-bridge")
$bridgeArgs = @("run", "python", "-m", "voxiot_bridge.cli")
if ($NoAudio) { $bridgeArgs += "--no-audio" }
if ($NoEsp32) { $bridgeArgs += "--no-esp32" }

uv sync --python 3.12 | Out-Null
& uv @bridgeArgs
