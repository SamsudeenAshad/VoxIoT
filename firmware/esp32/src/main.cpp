#include <Arduino.h>
#include <ArduinoJson.h>
#include <WiFi.h>
#include <WebSocketsClient.h>

#include "audio/i2s_hal.h"
#include "config.h"
#include "status_led.h"

static StatusLed statusLed(VOXIOT_LED_PIN);
static I2SAudioHAL audioHal;
static WebSocketsClient wsClient;

static String serialLineBuffer;
static bool wifiEnabled = false;
static bool wsConnected = false;
static unsigned long lastHeartbeatMs = 0;
static constexpr unsigned long HEARTBEAT_INTERVAL_MS = 5000;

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
        audioHal.flushSpeaker();
    } else if (strcmp(type, "module.toggle") == 0) {
        const char* modId = payload["module_id"] | "";
        bool enabled = payload["enabled"] | true;
        if (strcmp(modId, "onboard_led") == 0) {
            statusLed.setEnabled(enabled);
        } else if (strcmp(modId, "i2s_mic") == 0) {
            audioHal.setMicEnabled(enabled);
        } else if (strcmp(modId, "i2s_speaker") == 0) {
            audioHal.setSpeakerEnabled(enabled);
        }
        emitJsonFrame("device.heartbeat", false);
    } else if (strcmp(type, "device.command") == 0) {
        const char* cmd = payload["command"] | "";
        if (strcmp(cmd, "ping") == 0) {
            emitJsonFrame("device.heartbeat", false);
        } else if (strcmp(cmd, "set_led") == 0) {
            bool on = payload["args"]["on"] | true;
            statusLed.setManual(on);
        } else if (strcmp(cmd, "test_speaker") == 0) {
            audioHal.playTestChime();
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
            audioHal.writeSpeakerPcm(payload, length);
            break;
        default:
            break;
    }
}

static void pollSerialCommands() {
    while (Serial.available() > 0) {
        char c = static_cast<char>(Serial.read());
        if (c == '\n') {
            serialLineBuffer.trim();
            if (serialLineBuffer.length() > 0 && serialLineBuffer[0] == '{') {
                handleIncomingEnvelope(serialLineBuffer.c_str());
            }
            serialLineBuffer = "";
        } else if (serialLineBuffer.length() < 1024) {
            serialLineBuffer += c;
        }
    }
}

void setup() {
    Serial.begin(115200);
    delay(200);

    statusLed.begin();
    audioHal.begin();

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
        audioHal.playTestChime();
    }
    lastHeartbeatMs = millis();
}

void loop() {
    pollSerialCommands();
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
