#pragma once

#include <Arduino.h>
#include <cstddef>
#include <cstdint>

class I2SAudioHAL {
public:
    bool begin();
    bool isMicAttached() const;
    bool isSpeakerAttached() const;

    void setMicEnabled(bool enabled) { _micEnabled = enabled; }
    void setSpeakerEnabled(bool enabled) { _speakerEnabled = enabled; }
    bool isMicEnabled() const { return _micEnabled; }
    bool isSpeakerEnabled() const { return _speakerEnabled; }
    void setVolume(uint8_t percent);
    uint8_t volume() const { return _volumePct; }

    size_t readMicPcm(int16_t* dst, size_t maxSamples);
    size_t writeSpeakerPcm(const uint8_t* pcmBytes, size_t length);
    void flushSpeaker();
    void playTestChime();

private:
    void* _rxHandle = nullptr;
    void* _txHandle = nullptr;
    bool _micReady = false;
    bool _speakerReady = false;
    bool _micEnabled = true;
    bool _speakerEnabled = true;
    uint8_t _volumePct = 65;
};
