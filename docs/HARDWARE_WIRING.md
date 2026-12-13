# ESP32 Hardware Wiring Guide (INMP441 Mic + MAX98357A Speaker)

VoxIoT works out of the box today using your **Laptop Microphone & Speaker** (`AUDIO_ROUTE_MODE=laptop_bridge`) while your **ESP32 DevKit (CP2102)** provides live hardware telemetry and onboard LED (`GPIO 2`) pipeline state feedback.

When you are ready to move voice capture and playback directly onto your ESP32, wire an **INMP441 I2S MEMS Microphone** and a **MAX98357A I2S Class-D Amplifier** using the pinout configured in [config.h](../firmware/esp32/include/config.h).

---

## 1. CP2102 USB-to-UART Driver (Windows)

If Windows Device Manager shows `CP2102 USB to UART Bridge Controller` with **Code 28 (Driver not installed)**:
1. Download and install the official **Silicon Labs CP210x Universal Windows Driver** (`CP210xVCPInstaller_x64.exe`).
2. Reconnect the ESP32 and confirm a `COMx` port appears.
3. Flash the firmware using:
   ```powershell
   .\scripts\flash-esp32.ps1
   ```

---

## 2. INMP441 I2S Microphone Pinout (`I2S_NUM_0`)

| INMP441 Pin | ESP32 GPIO | Notes |
| :--- | :--- | :--- |
| `VDD` | `3V3` | 3.3V regulated power |
| `GND` | `GND` | Common ground |
| `L/R` | `GND` | Selects Left channel (`I2S_CHANNEL_FMT_ONLY_LEFT`) |
| `SCK` (BCLK) | `GPIO 14` | `VOXIOT_I2S_MIC_SCK` |
| `WS` (LRCLK) | `GPIO 15` | `VOXIOT_I2S_MIC_WS` |
| `SD` (DOUT) | `GPIO 32` | `VOXIOT_I2S_MIC_SD` |

---

## 3. MAX98357A I2S Speaker Amplifier Pinout (`I2S_NUM_1`)

| MAX98357A Pin | ESP32 GPIO | Notes |
| :--- | :--- | :--- |
| `VIN` | `5V` (or `3V3`) | 5V recommended for louder 4Ω/8Ω speaker output |
| `GND` | `GND` | Common ground |
| `BCLK` | `GPIO 26` | `VOXIOT_I2S_SPK_BCLK` |
| `LRC` | `GPIO 25` | `VOXIOT_I2S_SPK_LRC` |
| `DIN` | `GPIO 22` | `VOXIOT_I2S_SPK_DOUT` |
| `SPK+ / SPK-` | `4Ω–8Ω 3W Speaker` | Speaker terminals |

---

## 4. Switching from Laptop Audio to ESP32 Hardware Audio

1. Copy `firmware/esp32/include/secrets.example.h` to `firmware/esp32/include/secrets.h` and enter your Wi-Fi SSID, password, and laptop LAN IP.
2. In [platformio.ini](../firmware/esp32/platformio.ini), enable both hardware flags:
   ```ini
   -DVOXIOT_ENABLE_I2S_MIC=1
   -DVOXIOT_ENABLE_I2S_SPEAKER=1
   ```
3. Reflash the ESP32 (`.\scripts\flash-esp32.ps1`).
4. In the **Next.js Mission Control Dashboard** (`http://localhost:3000`), click **ESP32 I2S** in the top header (or set `AUDIO_ROUTE_MODE=esp32_i2s` in `.env`).
