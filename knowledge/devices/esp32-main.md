---
type: device
title: ESP32 Main Node
description: Primary ESP32 DevKit with CP2102 USB-to-UART bridge for voice actuation and status LED.
tags: [esp32, hardware, i2s, cp2102]
status: active
---

# ESP32 Main Node (`esp32-main`)

- **USB Bridge:** Silicon Labs CP2102 (`VID_10C4&PID_EA60`)
- **Current Mode:** Connected to laptop for telemetry & onboard LED (GPIO 2) pipeline feedback while Laptop Audio Bridge handles microphone & speaker.
- **Planned I2S Microphone (INMP441):** `SCK=GPIO14`, `WS=GPIO15`, `SD=GPIO32`
- **Planned I2S Speaker Amp (MAX98357A):** `BCLK=GPIO26`, `LRC=GPIO25`, `DOUT=GPIO22`
- **Project Reference:** [VoxIoT Voice Assistant](../projects/voxiot.md)
