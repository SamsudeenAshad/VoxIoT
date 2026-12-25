#include "i2s_hal.h"
#include "config.h"

#include <cmath>
#include <cstring>

#if VOXIOT_ENABLE_I2S_MIC || VOXIOT_ENABLE_I2S_SPEAKER
#include <driver/i2s_std.h>
#endif

namespace {
constexpr float kTwoPi = 6.28318530717958647692f;
}  // namespace

bool I2SAudioHAL::begin() {
    _volumePct = VOXIOT_SPEAKER_DEFAULT_VOL;
#if VOXIOT_ENABLE_I2S_MIC
    i2s_chan_config_t rxChanCfg = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
    rxChanCfg.dma_desc_num = 6;
    rxChanCfg.dma_frame_num = VOXIOT_FRAME_SAMPLES;

    i2s_chan_handle_t rxHandle = nullptr;
    if (i2s_new_channel(&rxChanCfg, nullptr, &rxHandle) == ESP_OK) {
        i2s_std_config_t micCfg = {
            I2S_STD_CLK_DEFAULT_CONFIG(VOXIOT_SAMPLE_RATE),
            I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_MONO),
            {
                I2S_GPIO_UNUSED,
                static_cast<gpio_num_t>(VOXIOT_I2S_MIC_SCK),
                static_cast<gpio_num_t>(VOXIOT_I2S_MIC_WS),
                I2S_GPIO_UNUSED,
                static_cast<gpio_num_t>(VOXIOT_I2S_MIC_SD),
                {0, 0, 0},
            },
        };
        micCfg.slot_cfg.slot_mask = I2S_STD_SLOT_LEFT;

        if (i2s_channel_init_std_mode(rxHandle, &micCfg) == ESP_OK &&
            i2s_channel_enable(rxHandle) == ESP_OK) {
            _rxHandle = rxHandle;
            _micReady = true;
        } else {
            i2s_del_channel(rxHandle);
        }
    }
#endif

#if VOXIOT_ENABLE_I2S_SPEAKER
    i2s_chan_config_t txChanCfg = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_1, I2S_ROLE_MASTER);
    txChanCfg.dma_desc_num = 8;
    txChanCfg.dma_frame_num = VOXIOT_FRAME_SAMPLES;
    txChanCfg.auto_clear = true;

    i2s_chan_handle_t txHandle = nullptr;
    if (i2s_new_channel(&txChanCfg, &txHandle, nullptr) == ESP_OK) {
        i2s_std_config_t spkCfg = {
            I2S_STD_CLK_DEFAULT_CONFIG(VOXIOT_SAMPLE_RATE),
            I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_MONO),
            {
                I2S_GPIO_UNUSED,
                static_cast<gpio_num_t>(VOXIOT_I2S_SPK_BCLK),
                static_cast<gpio_num_t>(VOXIOT_I2S_SPK_LRC),
                static_cast<gpio_num_t>(VOXIOT_I2S_SPK_DOUT),
                I2S_GPIO_UNUSED,
                {0, 0, 0},
            },
        };
        // Drive both L & R slots with the mono sample so MAX98357A gets full (L+R)/2 level
        spkCfg.slot_cfg.slot_mask = I2S_STD_SLOT_BOTH;

        if (i2s_channel_init_std_mode(txHandle, &spkCfg) == ESP_OK &&
            i2s_channel_enable(txHandle) == ESP_OK) {
            _txHandle = txHandle;
            _speakerReady = true;
        } else {
            i2s_del_channel(txHandle);
        }
    }
#endif
    return true;
}

bool I2SAudioHAL::isMicAttached() const {
    return _micReady;
}

bool I2SAudioHAL::isSpeakerAttached() const {
    return _speakerReady;
}

size_t I2SAudioHAL::readMicPcm(int16_t* dst, size_t maxSamples) {
#if VOXIOT_ENABLE_I2S_MIC
    if (!_micReady || !_micEnabled || !_rxHandle || !dst || maxSamples == 0) return 0;
    size_t bytesRead = 0;
    auto handle = static_cast<i2s_chan_handle_t>(_rxHandle);
    if (i2s_channel_read(handle, dst, maxSamples * sizeof(int16_t), &bytesRead, 20) == ESP_OK) {
        return bytesRead / sizeof(int16_t);
    }
#else
    (void)dst;
    (void)maxSamples;
#endif
    return 0;
}

void I2SAudioHAL::setVolume(uint8_t percent) {
    _volumePct = (percent > 100) ? 100 : percent;
}

size_t I2SAudioHAL::writeSpeakerPcm(const uint8_t* pcmBytes, size_t length) {
#if VOXIOT_ENABLE_I2S_SPEAKER
    if (!_speakerReady || !_speakerEnabled || !_txHandle || !pcmBytes || length < 2) return 0;
    const size_t alignedLen = length & ~static_cast<size_t>(1);
    auto handle = static_cast<i2s_chan_handle_t>(_txHandle);

    if (_volumePct >= 100) {
        size_t bytesWritten = 0;
        if (i2s_channel_write(handle, pcmBytes, alignedLen, &bytesWritten, 200) == ESP_OK) {
            return bytesWritten;
        }
        return 0;
    }

    int16_t scaled[VOXIOT_FRAME_SAMPLES];
    const auto* src = reinterpret_cast<const int16_t*>(pcmBytes);
    const size_t totalSamples = alignedLen / sizeof(int16_t);
    size_t offset = 0;
    size_t totalBytesWritten = 0;
    const int32_t gain = static_cast<int32_t>(_volumePct);

    while (offset < totalSamples) {
        const size_t chunk = (totalSamples - offset < VOXIOT_FRAME_SAMPLES)
                                 ? (totalSamples - offset)
                                 : VOXIOT_FRAME_SAMPLES;
        for (size_t i = 0; i < chunk; ++i) {
            scaled[i] = static_cast<int16_t>((static_cast<int32_t>(src[offset + i]) * gain) / 100);
        }
        size_t written = 0;
        if (i2s_channel_write(handle, scaled, chunk * sizeof(int16_t), &written, 200) != ESP_OK) {
            break;
        }
        totalBytesWritten += written;
        offset += chunk;
    }
    return totalBytesWritten;
#else
    (void)pcmBytes;
    (void)length;
#endif
    return 0;
}

void I2SAudioHAL::flushSpeaker() {
#if VOXIOT_ENABLE_I2S_SPEAKER
    if (!_speakerReady || !_txHandle) return;
    int16_t zeros[VOXIOT_FRAME_SAMPLES];
    std::memset(zeros, 0, sizeof(zeros));
    auto handle = static_cast<i2s_chan_handle_t>(_txHandle);
    size_t written = 0;
    for (int i = 0; i < 4; ++i) {
        i2s_channel_write(handle, zeros, sizeof(zeros), &written, 50);
    }
#endif
}

void I2SAudioHAL::playTestChime() {
#if VOXIOT_ENABLE_I2S_SPEAKER
    if (!_speakerReady || !_speakerEnabled || !_txHandle) return;

    struct Note {
        float freqHz;
        uint32_t durationMs;
    };
    static constexpr Note kNotes[] = {
        {523.25f, 150},  // C5
        {659.25f, 150},  // E5
        {783.99f, 220},  // G5
    };
    static constexpr float kAmplitude = 9000.0f;  // ~27% full-scale: crisp & USB 5V brownout-safe

    int16_t frame[VOXIOT_FRAME_SAMPLES];
    auto handle = static_cast<i2s_chan_handle_t>(_txHandle);
    size_t written = 0;

    for (const auto& note : kNotes) {
        const size_t totalSamples = (static_cast<size_t>(VOXIOT_SAMPLE_RATE) * note.durationMs) / 1000;
        const size_t fadeSamples = (static_cast<size_t>(VOXIOT_SAMPLE_RATE) * 15) / 1000;
        size_t generated = 0;

        while (generated < totalSamples) {
            const size_t chunk = (totalSamples - generated < VOXIOT_FRAME_SAMPLES)
                                     ? (totalSamples - generated)
                                     : VOXIOT_FRAME_SAMPLES;
            for (size_t i = 0; i < chunk; ++i) {
                const size_t idx = generated + i;
                float env = 1.0f;
                if (idx < fadeSamples) {
                    env = static_cast<float>(idx) / static_cast<float>(fadeSamples);
                } else if (idx + fadeSamples > totalSamples) {
                    env = static_cast<float>(totalSamples - idx) / static_cast<float>(fadeSamples);
                }
                const float phase = kTwoPi * note.freqHz * (static_cast<float>(idx) / VOXIOT_SAMPLE_RATE);
                frame[i] = static_cast<int16_t>(std::sin(phase) * kAmplitude * env);
            }
            i2s_channel_write(handle, frame, chunk * sizeof(int16_t), &written, 200);
            generated += chunk;
        }
    }

    // Drain DMA buffer cleanly with 80ms silence so speaker ends pop-free
    flushSpeaker();
#endif
}
