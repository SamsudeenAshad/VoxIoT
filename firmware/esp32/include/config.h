#pragma once

#include <Arduino.h>

// Firmware & Device Identity
#ifndef VOXIOT_DEVICE_ID
#define VOXIOT_DEVICE_ID "esp32-main"
#endif

#ifndef VOXIOT_FIRMWARE_VERSION
#define VOXIOT_FIRMWARE_VERSION "0.1.0"
#endif

// Onboard Status LED (GPIO 2 on most ESP32 DevKit v1 CP2102 boards)
#ifndef VOXIOT_LED_PIN
#define VOXIOT_LED_PIN 2
#endif

// Toggle these flags to 1 in platformio.ini once external I2S modules are wired
#ifndef VOXIOT_ENABLE_I2S_MIC
#define VOXIOT_ENABLE_I2S_MIC 0
#endif

#ifndef VOXIOT_ENABLE_I2S_SPEAKER
#define VOXIOT_ENABLE_I2S_SPEAKER 0
#endif

// Audio Format (must match VoxIoT Wire Protocol v1: 16kHz 16-bit mono PCM)
#define VOXIOT_SAMPLE_RATE 16000
#define VOXIOT_FRAME_SAMPLES 320  // 20 ms

// USB Serial Link Baudrate (460800 baud supports real-time 16kHz 16-bit PCM + JSON telemetry)
#ifndef VOXIOT_SERIAL_BAUD
#define VOXIOT_SERIAL_BAUD 460800
#endif

// Default software volume percent (65% is loud & clear while staying USB 5V brownout-safe)
#ifndef VOXIOT_SPEAKER_DEFAULT_VOL
#define VOXIOT_SPEAKER_DEFAULT_VOL 65
#endif

// Planned INMP441 I2S Microphone Pinout
#define VOXIOT_I2S_MIC_SCK 14
#define VOXIOT_I2S_MIC_WS  15
#define VOXIOT_I2S_MIC_SD  32

// MAX98357A I2S Speaker Amplifier Pinout (single-side header next to VIN/GND)
#define VOXIOT_I2S_SPK_BCLK 27
#define VOXIOT_I2S_SPK_LRC  26
#define VOXIOT_I2S_SPK_DOUT 25

// Optional Wi-Fi & Gateway settings (override via include/secrets.h)
#if __has_include("secrets.h")
#include "secrets.h"
#endif

#ifndef VOXIOT_WIFI_SSID
#define VOXIOT_WIFI_SSID ""
#endif

#ifndef VOXIOT_WIFI_PASSWORD
#define VOXIOT_WIFI_PASSWORD ""
#endif

#ifndef VOXIOT_GATEWAY_HOST
#define VOXIOT_GATEWAY_HOST "192.168.1.100"
#endif

#ifndef VOXIOT_GATEWAY_PORT
#define VOXIOT_GATEWAY_PORT 8080
#endif
