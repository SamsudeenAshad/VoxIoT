#include "status_led.h"
#include <cstring>

StatusLed::StatusLed(uint8_t pin) : _pin(pin) {}

void StatusLed::begin() {
    pinMode(_pin, OUTPUT);
    writePin(false);
}

void StatusLed::setEnabled(bool enabled) {
    _enabled = enabled;
    if (!_enabled) {
        writePin(false);
    }
}

void StatusLed::setStageFromString(const char* stage) {
    if (!stage) return;
    if (strcmp(stage, "listening") == 0) {
        _state = PipelineLedState::LISTENING;
    } else if (strcmp(stage, "transcribing") == 0 || strcmp(stage, "retrieving") == 0 ||
               strcmp(stage, "thinking") == 0 || strcmp(stage, "synthesizing") == 0) {
        _state = PipelineLedState::THINKING;
    } else if (strcmp(stage, "speaking") == 0) {
        _state = PipelineLedState::SPEAKING;
    } else if (strcmp(stage, "error") == 0) {
        _state = PipelineLedState::ERROR_STATE;
    } else {
        _state = PipelineLedState::IDLE;
    }
}

void StatusLed::setManual(bool on) {
    _state = on ? PipelineLedState::MANUAL_ON : PipelineLedState::MANUAL_OFF;
}

void StatusLed::writePin(bool on) {
    _ledOn = on;
    digitalWrite(_pin, on ? HIGH : LOW);
}

void StatusLed::tick() {
    if (!_enabled) {
        if (_ledOn) writePin(false);
        return;
    }

    const unsigned long now = millis();
    switch (_state) {
        case PipelineLedState::IDLE:
        case PipelineLedState::MANUAL_OFF:
            if (_ledOn) writePin(false);
            break;
        case PipelineLedState::SPEAKING:
        case PipelineLedState::MANUAL_ON:
            if (!_ledOn) writePin(true);
            break;
        case PipelineLedState::LISTENING:
            if (now - _lastToggleMs >= 450) {
                _lastToggleMs = now;
                writePin(!_ledOn);
            }
            break;
        case PipelineLedState::THINKING:
            if (now - _lastToggleMs >= 140) {
                _lastToggleMs = now;
                writePin(!_ledOn);
            }
            break;
        case PipelineLedState::ERROR_STATE:
            if (now - _lastToggleMs >= 80) {
                _lastToggleMs = now;
                writePin(!_ledOn);
            }
            break;
    }
}
