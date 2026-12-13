#pragma once

#include <Arduino.h>

enum class PipelineLedState {
    IDLE,
    LISTENING,
    THINKING,
    SPEAKING,
    ERROR_STATE,
    MANUAL_ON,
    MANUAL_OFF,
};

class StatusLed {
public:
    explicit StatusLed(uint8_t pin);
    void begin();
    void setEnabled(bool enabled);
    bool isEnabled() const { return _enabled; }
    void setStageFromString(const char* stage);
    void setManual(bool on);
    void tick();

private:
    uint8_t _pin;
    bool _enabled = true;
    bool _ledOn = false;
    PipelineLedState _state = PipelineLedState::IDLE;
    unsigned long _lastToggleMs = 0;

    void writePin(bool on);
};
