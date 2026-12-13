#include "i2s_hal.h"
#include "config.h"

#if VOXIOT_ENABLE_I2S_MIC || VOXIOT_ENABLE_I2S_SPEAKER
#include <driver/i2s.h>
#endif

bool I2SAudioHAL::begin() {
#if VOXIOT_ENABLE_I2S_MIC
    i2s_config_t micCfg = {};
    micCfg.mode = static_cast<i2s_mode_t>(I2S_MODE_MASTER | I2S_MODE_RX);
    micCfg.sample_rate = VOXIOT_SAMPLE_RATE;
    micCfg.bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT;
    micCfg.channel_format = I2S_CHANNEL_FMT_ONLY_LEFT;
    micCfg.communication_format = I2S_COMM_FORMAT_STAND_I2S;
    micCfg.intr_alloc_flags = ESP_INTR_FLAG_LEVEL1;
    micCfg.dma_buf_count = 6;
    micCfg.dma_buf_len = VOXIOT_FRAME_SAMPLES;
    micCfg.use_apll = false;

    i2s_pin_config_t micPins = {};
    micPins.bck_io_num = VOXIOT_I2S_MIC_SCK;
    micPins.ws_io_num = VOXIOT_I2S_MIC_WS;
    micPins.data_out_num = I2S_PIN_NO_CHANGE;
    micPins.data_in_num = VOXIOT_I2S_MIC_SD;

    if (i2s_driver_install(I2S_NUM_0, &micCfg, 0, nullptr) == ESP_OK &&
        i2s_set_pin(I2S_NUM_0, &micPins) == ESP_OK) {
        _micReady = true;
    }
#endif

#if VOXIOT_ENABLE_I2S_SPEAKER
    i2s_config_t spkCfg = {};
    spkCfg.mode = static_cast<i2s_mode_t>(I2S_MODE_MASTER | I2S_MODE_TX);
    spkCfg.sample_rate = VOXIOT_SAMPLE_RATE;
    spkCfg.bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT;
    spkCfg.channel_format = I2S_CHANNEL_FMT_ONLY_LEFT;
    spkCfg.communication_format = I2S_COMM_FORMAT_STAND_I2S;
    spkCfg.intr_alloc_flags = ESP_INTR_FLAG_LEVEL1;
    spkCfg.dma_buf_count = 8;
    spkCfg.dma_buf_len = VOXIOT_FRAME_SAMPLES;
    spkCfg.use_apll = false;
    spkCfg.tx_desc_auto_clear = true;

    i2s_pin_config_t spkPins = {};
    spkPins.bck_io_num = VOXIOT_I2S_SPK_BCLK;
    spkPins.ws_io_num = VOXIOT_I2S_SPK_LRC;
    spkPins.data_out_num = VOXIOT_I2S_SPK_DOUT;
    spkPins.data_in_num = I2S_PIN_NO_CHANGE;

    if (i2s_driver_install(I2S_NUM_1, &spkCfg, 0, nullptr) == ESP_OK &&
        i2s_set_pin(I2S_NUM_1, &spkPins) == ESP_OK) {
        _speakerReady = true;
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
    if (!_micReady || !_micEnabled || !dst || maxSamples == 0) return 0;
    size_t bytesRead = 0;
    if (i2s_read(I2S_NUM_0, dst, maxSamples * sizeof(int16_t), &bytesRead, 10 / portTICK_PERIOD_MS) == ESP_OK) {
        return bytesRead / sizeof(int16_t);
    }
#else
    (void)dst;
    (void)maxSamples;
#endif
    return 0;
}

size_t I2SAudioHAL::writeSpeakerPcm(const uint8_t* pcmBytes, size_t length) {
#if VOXIOT_ENABLE_I2S_SPEAKER
    if (!_speakerReady || !_speakerEnabled || !pcmBytes || length == 0) return 0;
    size_t bytesWritten = 0;
    if (i2s_write(I2S_NUM_1, pcmBytes, length, &bytesWritten, 20 / portTICK_PERIOD_MS) == ESP_OK) {
        return bytesWritten;
    }
#else
    (void)pcmBytes;
    (void)length;
#endif
    return 0;
}

void I2SAudioHAL::flushSpeaker() {
#if VOXIOT_ENABLE_I2S_SPEAKER
    if (_speakerReady) {
        i2s_zero_dma_buffer(I2S_NUM_1);
    }
#endif
}
