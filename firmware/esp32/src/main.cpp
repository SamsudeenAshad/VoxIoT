#include <Arduino.h>
#include <ArduinoJson.h>
#include <WiFi.h>
#include <WebSocketsClient.h>
#include <freertos/FreeRTOS.h>
#include <freertos/stream_buffer.h>
#include <freertos/task.h>

#include "audio/i2s_hal.h"
#include "config.h"
#include "status_led.h"

static StatusLed statusLed(VOXIOT_LED_PIN);
static I2SAudioHAL audioHal;
static WebSocketsClient wsClient;

// 32 KB FreeRTOS audio jitter buffer (~1.02s of 16kHz 16-bit mono PCM)
static constexpr size_t AUDIO_STREAM_BUF_BYTES = 32768;
static constexpr size_t MAX_SERIAL_PCM_FRAME = 1280;
static constexpr uint8_t AUDIO_SYNC_0 = 0xAA;
static constexpr uint8_t AUDIO_SYNC_1 = 0x55;

static StreamBufferHandle_t audioStreamBuf = nullptr;
static volatile bool audioFlushRequested = false;
static volatile bool chimeRequested = false;
static volatile uint32_t audioFramesRx = 0;

enum class SerialRxState : uint8_t {
    IDLE = 0,
    SYNC2,
    LEN_LO,
    LEN_HI,
    PCM_DATA,
    JSON_LINE,
};

static SerialRxState rxState = SerialRxState::IDLE;
static uint8_t rxLenLo = 0;
static uint16_t rxFrameLen = 0;
static uint16_t rxFramePos = 0;
static uint8_t rxPcmBuf[MAX_SERIAL_PCM_FRAME];
static String serialLineBuffer;

static bool wifiEnabled = false;
static bool wsConnected = false;
static unsigned long lastHeartbeatMs = 0;
static constexpr unsigned long HEARTBEAT_INTERVAL_MS = 5000;

static void enqueueSpeakerPcm(const uint8_t* data, size_t len) {
    if (!audioStreamBuf || !audioHal.isSpeakerEnabled() || !data || len == 0) {
        return;
    }
    xStreamBufferSend(audioStreamBuf, data, len, pdMS_TO_TICKS(15));
    audioFramesRx = audioFramesRx + 1;
}

static void audioPlaybackTask(void* /*arg*/) {
    uint8_t outBuf[VOXIOT_FRAME_SAMPLES * sizeof(int16_t)];
    bool wasPlaying = false;

    for (;;) {
        if (audioFlushRequested) {
            audioFlushRequested = false;
            while (xStreamBufferReceive(audioStreamBuf, outBuf, sizeof(outBuf), 0) > 0) {
                // Drain queued audio immediately for barge-in
            }
            audioHal.flushSpeaker();
            wasPlaying = false;
        }

        if (chimeRequested) {
            chimeRequested = false;
            while (xStreamBufferReceive(audioStreamBuf, outBuf, sizeof(outBuf), 0) > 0) {
            }
            audioHal.playTestChime();
            wasPlaying = false;
            continue;
        }

        const size_t received = xStreamBufferReceive(
            audioStreamBuf, outBuf, sizeof(outBuf), pdMS_TO_TICKS(25));
        if (received >= 2) {
            audioHal.writeSpeakerPcm(outBuf, received & ~static_cast<size_t>(1));
            wasPlaying = true;
        } else if (wasPlaying) {
            audioHal.flushSpeaker();
            wasPlaying = false;
        }
    }
}

static void appendModuleArray(JsonArray modules) {
    JsonObject mic = modules.add<JsonObject>();
    mic["id"] = "i2s_mic";
    mic["name"] = "I2S Microphone (INMP441)";
    mic["kind"] = "microphone";
    mic["attached"] = audioHal.isMicAttached();
    mic["enabled"] = audioHal.isMicEnabled();
    mic["status"] = !audioHal.isMicAttached()
                        ? "not_attached"
                        : (audioHal.isMicEnabled() ? "online" : "disabled");

    JsonObject spk = modules.add<JsonObject>();
    spk["id"] = "i2s_speaker";
    spk["name"] = "I2S Speaker Amp (MAX98357A)";
    spk["kind"] = "speaker";
    spk["attached"] = audioHal.isSpeakerAttached();
    spk["enabled"] = audioHal.isSpeakerEnabled();
    spk["status"] = !audioHal.isSpeakerAttached()
                        ? "not_attached"
                        : (audioHal.isSpeakerEnabled() ? "online" : "disabled");

    JsonObject led = modules.add<JsonObject>();
    led["id"] = "onboard_led";
    led["name"] = "Status LED (GPIO 2)";
    led["kind"] = "led";
    led["attached"] = true;
    led["enabled"] = statusLed.isEnabled();
    led["status"] = statusLed.isEnabled() ? "online" : "disabled";
}

static void emitJsonFrame(const char* eventType, bool includeIdentity) {
    JsonDocument doc;
    doc["type"] = eventType;
    doc["source"] = VOXIOT_DEVICE_ID;
    JsonObject payload = doc["payload"].to<JsonObject>();
    payload["device_id"] = VOXIOT_DEVICE_ID;

    if (includeIdentity) {
        payload["name"] = "ESP32 Voice Node (CP2102)";
        payload["kind"] = "esp32";
        payload["firmware_version"] = VOXIOT_FIRMWARE_VERSION;
        payload["transport"] = wsConnected ? "websocket" : "usb_serial";
    }

    JsonObject metrics = payload["metrics"].to<JsonObject>();
    metrics["free_heap"] = ESP.getFreeHeap();
    metrics["uptime_s"] = millis() / 1000;
    metrics["cpu_mhz"] = ESP.getCpuFreqMHz();
    metrics["volume_pct"] = audioHal.volume();
    metrics["audio_frames_rx"] = static_cast<uint32_t>(audioFramesRx);
    metrics["wifi_rssi"] = (WiFi.status() == WL_CONNECTED) ? WiFi.RSSI() : 0;
    metrics["wifi_connected"] = (WiFi.status() == WL_CONNECTED);

    appendModuleArray(payload["modules"].to<JsonArray>());

    String out;
    serializeJson(doc, out);
    Serial.println(out);
    if (wsConnected) {
        wsClient.sendTXT(out);
    }
}

static void handleIncomingEnvelope(const char* jsonText) {
    JsonDocument doc;
    DeserializationError err = deserializeJson(doc, jsonText);
    if (err) {
        return;
    }

    const char* type = doc["type"] | "";
    JsonObject payload = doc["payload"];

    if (strcmp(type, "pipeline.state") == 0) {
        const char* stage = payload["stage"] | "idle";
        statusLed.setStageFromString(stage);
    } else if (strcmp(type, "audio.flush") == 0) {
        audioFlushRequested = true;
    } else if (strcmp(type, "module.toggle") == 0) {
        const char* modId = payload["module_id"] | "";
        bool enabled = payload["enabled"] | true;
        if (strcmp(modId, "onboard_led") == 0) {
            statusLed.setEnabled(enabled);
        } else if (strcmp(modId, "i2s_mic") == 0) {
            audioHal.setMicEnabled(enabled);
        } else if (strcmp(modId, "i2s_speaker") == 0) {
            audioHal.setSpeakerEnabled(enabled);
            if (!enabled) {
                audioFlushRequested = true;
            }
        }
        emitJsonFrame("device.heartbeat", false);
    } else if (strcmp(type, "device.command") == 0) {
        const char* cmd = payload["command"] | "";
        if (strcmp(cmd, "ping") == 0) {
            emitJsonFrame("device.heartbeat", false);
        } else if (strcmp(cmd, "set_led") == 0) {
            bool on = payload["args"]["on"] | true;
            statusLed.setManual(on);
        } else if (strcmp(cmd, "set_volume") == 0) {
            int vol = payload["args"]["volume"] | VOXIOT_SPEAKER_DEFAULT_VOL;
            if (vol < 0) vol = 0;
            if (vol > 100) vol = 100;
            audioHal.setVolume(static_cast<uint8_t>(vol));
            emitJsonFrame("device.heartbeat", false);
        } else if (strcmp(cmd, "test_speaker") == 0) {
            chimeRequested = true;
            emitJsonFrame("device.heartbeat", false);
        } else if (strcmp(cmd, "reboot") == 0) {
            emitJsonFrame("device.heartbeat", false);
            delay(150);
            ESP.restart();
        }
    }
}

static void onWebSocketEvent(WStype_t type, uint8_t* payload, size_t length) {
    switch (type) {
        case WStype_CONNECTED:
            wsConnected = true;
            emitJsonFrame("device.hello", true);
            break;
        case WStype_DISCONNECTED:
            wsConnected = false;
            break;
        case WStype_TEXT:
            handleIncomingEnvelope(reinterpret_cast<const char*>(payload));
            break;
        case WStype_BIN:
            enqueueSpeakerPcm(payload, length);
            break;
        default:
            break;
    }
}

static void pollSerialStream() {
    while (Serial.available() > 0) {
        if (rxState == SerialRxState::PCM_DATA) {
            const size_t avail = static_cast<size_t>(Serial.available());
            const size_t remaining = rxFrameLen - rxFramePos;
            const size_t toRead = (avail < remaining) ? avail : remaining;
            const size_t got = Serial.read(rxPcmBuf + rxFramePos, toRead);
            rxFramePos += static_cast<uint16_t>(got);
            if (rxFramePos >= rxFrameLen) {
                enqueueSpeakerPcm(rxPcmBuf, rxFrameLen);
                rxState = SerialRxState::IDLE;
            }
            continue;
        }

        const int raw = Serial.read();
        if (raw < 0) {
            break;
        }
        const uint8_t b = static_cast<uint8_t>(raw);

        switch (rxState) {
            case SerialRxState::IDLE:
                if (b == AUDIO_SYNC_0) {
                    rxState = SerialRxState::SYNC2;
                } else if (b == '{') {
                    serialLineBuffer = "{";
                    rxState = SerialRxState::JSON_LINE;
                }
                break;

            case SerialRxState::SYNC2:
                if (b == AUDIO_SYNC_1) {
                    rxState = SerialRxState::LEN_LO;
                } else if (b == AUDIO_SYNC_0) {
                    rxState = SerialRxState::SYNC2;
                } else if (b == '{') {
                    serialLineBuffer = "{";
                    rxState = SerialRxState::JSON_LINE;
                } else {
                    rxState = SerialRxState::IDLE;
                }
                break;

            case SerialRxState::LEN_LO:
                rxLenLo = b;
                rxState = SerialRxState::LEN_HI;
                break;

            case SerialRxState::LEN_HI:
                rxFrameLen = static_cast<uint16_t>(rxLenLo) | (static_cast<uint16_t>(b) << 8);
                if (rxFrameLen == 0 || rxFrameLen > MAX_SERIAL_PCM_FRAME) {
                    rxState = SerialRxState::IDLE;
                } else {
                    rxFramePos = 0;
                    rxState = SerialRxState::PCM_DATA;
                }
                break;

            case SerialRxState::JSON_LINE:
                if (b == '\n') {
                    serialLineBuffer.trim();
                    if (serialLineBuffer.length() > 0 && serialLineBuffer[0] == '{') {
                        handleIncomingEnvelope(serialLineBuffer.c_str());
                    }
                    serialLineBuffer = "";
                    rxState = SerialRxState::IDLE;
                } else if (serialLineBuffer.length() < 1024) {
                    serialLineBuffer += static_cast<char>(b);
                } else {
                    serialLineBuffer = "";
                    rxState = SerialRxState::IDLE;
                }
                break;

            case SerialRxState::PCM_DATA:
                break;
        }
    }
}

void setup() {
    Serial.setRxBufferSize(16384);
    Serial.begin(VOXIOT_SERIAL_BAUD);
    delay(200);

    statusLed.begin();
    audioHal.begin();

    audioStreamBuf = xStreamBufferCreate(AUDIO_STREAM_BUF_BYTES, 1);
    if (audioStreamBuf != nullptr && audioHal.isSpeakerAttached()) {
        xTaskCreatePinnedToCore(audioPlaybackTask, "audio_play", 4096, nullptr, 2, nullptr, 0);
    }

    // Optional Wi-Fi WebSocket mode if credentials were configured in include/secrets.h
    if (strlen(VOXIOT_WIFI_SSID) > 0) {
        wifiEnabled = true;
        WiFi.mode(WIFI_STA);
        WiFi.begin(VOXIOT_WIFI_SSID, VOXIOT_WIFI_PASSWORD);
        unsigned long start = millis();
        while (WiFi.status() != WL_CONNECTED && millis() - start < 8000) {
            delay(200);
        }
        if (WiFi.status() == WL_CONNECTED) {
            String path = String("/ws/edge?device_id=") + VOXIOT_DEVICE_ID + "&kind=esp32";
            wsClient.begin(VOXIOT_GATEWAY_HOST, VOXIOT_GATEWAY_PORT, path);
            wsClient.onEvent(onWebSocketEvent);
            wsClient.setReconnectInterval(3000);
        }
    }

    emitJsonFrame("device.hello", true);
    if (audioHal.isSpeakerAttached() && audioHal.isSpeakerEnabled()) {
        chimeRequested = true;
    }
    lastHeartbeatMs = millis();
}

void loop() {
    pollSerialStream();
    statusLed.tick();

    if (wifiEnabled) {
        wsClient.loop();
    }

#if VOXIOT_ENABLE_I2S_MIC
    if (wsConnected && audioHal.isMicAttached() && audioHal.isMicEnabled()) {
        static int16_t pcmBuf[VOXIOT_FRAME_SAMPLES];
        size_t n = audioHal.readMicPcm(pcmBuf, VOXIOT_FRAME_SAMPLES);
        if (n > 0) {
            wsClient.sendBIN(reinterpret_cast<uint8_t*>(pcmBuf), n * sizeof(int16_t));
        }
    }
#endif

    unsigned long now = millis();
    if (now - lastHeartbeatMs >= HEARTBEAT_INTERVAL_MS) {
        lastHeartbeatMs = now;
        emitJsonFrame("device.heartbeat", false);
    }
}
