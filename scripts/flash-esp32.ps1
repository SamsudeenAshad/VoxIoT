<#
.SYNOPSIS
    Diagnoses the connected ESP32 (CP2102/CH340) COM port and flashes VoxIoT firmware via PlatformIO.
#>
param(
    [string]$Port = "",
    [switch]$Monitor
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$FirmwareDir = Join-Path $RepoRoot "firmware\esp32"

Write-Host "=== VoxIoT ESP32 Firmware Flasher ===" -ForegroundColor Cyan

# Check for Silicon Labs CP2102 missing driver (Code 28)
$cp2102 = Get-PnpDevice | Where-Object { $_.InstanceId -match "VID_10C4&PID_EA60" }
if ($cp2102 -and $cp2102.Status -ne "OK") {
    Write-Host "[ACTION REQUIRED] CP2102 USB-to-UART Bridge detected, but Windows driver is missing (Status: $($cp2102.Status))." -ForegroundColor Yellow
    Write-Host "Install the official Silicon Labs CP210x Universal Windows Driver:" -ForegroundColor White
    Write-Host "  https://www.silabs.com/developers/usb-to-uart-bridge-vcp-drivers" -ForegroundColor Cyan
    Write-Host "After installing, unplug/replug your ESP32 and re-run this script." -ForegroundColor White
    exit 1
}

$ports = Get-CimInstance Win32_SerialPort | Select-Object DeviceID, Name
if (-not $Port -and -not $ports) {
    Write-Host "[ERROR] No COM serial ports detected. Check USB data cable and driver installation." -ForegroundColor Red
    exit 1
}

Write-Host "Detected Serial Ports:" -ForegroundColor Green
$ports | Format-Table -AutoSize

$pioCmd = Get-Command pio -ErrorAction SilentlyContinue
if (-not $pioCmd) {
    Write-Host "[INFO] Installing PlatformIO via uv tool..." -ForegroundColor Yellow
    uv tool install platformio
}

Set-Location $FirmwareDir
$pioArgs = @("run", "-e", "esp32dev", "-t", "upload")
if ($Port) {
    $pioArgs += @("--upload-port", $Port)
}

Write-Host "Building and flashing firmware/esp32..." -ForegroundColor Green
& pio @pioArgs
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

if ($Monitor) {
    & pio device monitor -b 115200
}
