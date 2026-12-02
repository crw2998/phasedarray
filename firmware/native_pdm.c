/* Controller E / module D, native four-line capture. ESP-IDF v5.5.1 API.
 * Based on Espressif's public PDM multi-line configuration; local hardware not qualified.
 */
#include "native_pdm.h"
#include <string.h>
#include "driver/gpio.h"
#include "driver/i2s_pdm.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"
#include "esp_attr.h"
#if !CONFIG_IDF_TARGET_ESP32S3
#error "This interface requires ESP32-S3 I2S0 with four PDM RX lines"
#endif
#define MIC_POWER GPIO_NUM_21
#define CLOCK_DISABLE GPIO_NUM_12
#define FAULT GPIO_NUM_47
#define FRAME_BYTES 16
static i2s_chan_handle_t rx;
static uint8_t mask, mapping[8];
static size_t channels, pending_bytes;
static uint8_t pending[2048 + FRAME_BYTES];
/* ISR only sets this byte; the caller clears it before callbacks are enabled.
 * BSS/DRAM placement and an IRAM callback also support CONFIG_I2S_ISR_IRAM_SAFE. */
static DRAM_ATTR volatile bool rx_overflow;
static bool IRAM_ATTR on_receive_overflow(i2s_chan_handle_t handle,
                                         i2s_event_data_t *event, void *context) {
    (void)handle;
    (void)event;
    (void)context;
    rx_overflow = true;
    return false;
}
static esp_err_t controls_init(void) {
    /* Preload output latches before enabling output drivers. */
    gpio_set_level(CLOCK_DISABLE, 1);
    gpio_set_level(MIC_POWER, 0);
    gpio_config_t cfg = {
        .pin_bit_mask = (1ULL << CLOCK_DISABLE) | (1ULL << MIC_POWER),
        .mode = GPIO_MODE_OUTPUT,
    };
    esp_err_t e = gpio_config(&cfg);
    if (e != ESP_OK) return e;
    cfg.pin_bit_mask = 1ULL << FAULT;
    cfg.mode = GPIO_MODE_INPUT;
    return gpio_config(&cfg);
}
esp_err_t native_pdm_stop(void) {
    gpio_set_level(CLOCK_DISABLE, 1);
    gpio_set_level(MIC_POWER, 0); /* Also disables TPS7A20, engaging active discharge. */
    esp_err_t first = ESP_OK;
    if (rx) {
        first = i2s_channel_disable(rx);
        esp_err_t e = i2s_del_channel(rx);
        if (e != ESP_OK) first = e;
        rx = NULL;
    }
    mask = 0;
    pending_bytes = 0;
    return rx_overflow ? NATIVE_PDM_ERR_DROPPED_FRAME : first;
}
esp_err_t native_pdm_start(uint8_t ports, const uint8_t order[8], bool qualified) {
    if (rx) return ESP_ERR_INVALID_STATE;
    if (!ports || !order || !qualified) return ESP_ERR_INVALID_ARG;
    unsigned seen = 0;
    for (unsigned p = 0; p < 8; ++p) {
        if (order[p] > 7 || (seen & (1U << order[p]))) return ESP_ERR_INVALID_ARG;
        seen |= 1U << order[p];
    }
    rx_overflow = false;
    esp_err_t e = controls_init();
    if (e != ESP_OK) return e;
    i2s_chan_config_t channel = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
    /* 32 x 2048-byte descriptors = 1024 x 64 = 4096 frames, about 85 ms at 48 kHz
     * (64 KB of internal DMA RAM). 8 (21 ms) overflowed on every epoch on the E7
     * with Wi-Fi active (2026-12-01). */
    channel.dma_desc_num = 32;
    /* IDF 5.5.1 sizes a PDM DMA descriptor using two 16-bit slots even when
     * four input lines are enabled. 512 gives 2048 bytes: 128 eight-slot
     * sample frames, rather than the 512-byte descriptors produced by 128. */
    channel.dma_frame_num = 512;
    e = i2s_new_channel(&channel, NULL, &rx);
    if (e != ESP_OK) goto fail;
    i2s_pdm_rx_config_t cfg = {
        .clk_cfg = I2S_PDM_RX_CLK_DEFAULT_CONFIG(48000),
        .slot_cfg = I2S_PDM_RX_SLOT_PCM_FMT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_STEREO),
        .gpio_cfg = {.clk = GPIO_NUM_10, .dins = {GPIO_NUM_5, GPIO_NUM_6, GPIO_NUM_7, GPIO_NUM_15}, .invert_flags = {.clk_inv = false}},
    };
    cfg.clk_cfg.bclk_div = 16;
    cfg.clk_cfg.dn_sample_mode = I2S_PDM_DSR_8S; /* 8 x 8 =64 PDM clocks/sample. */
    cfg.slot_cfg.slot_mask = I2S_PDM_LINE_SLOT_ALL;
    e = i2s_channel_init_pdm_rx_mode(rx, &cfg);
    if (e != ESP_OK) goto fail;
    const i2s_event_callbacks_t callbacks = {.on_recv_q_ovf = on_receive_overflow};
    e = i2s_channel_register_event_callback(rx, &callbacks, NULL);
    if (e != ESP_OK) goto fail;
    e = gpio_set_drive_capability(GPIO_NUM_10, GPIO_DRIVE_CAP_3);
    if (e != ESP_OK) goto fail;
    gpio_set_level(MIC_POWER, 1);
    vTaskDelay(pdMS_TO_TICKS(10));
    if (!gpio_get_level(FAULT)) {e = ESP_ERR_INVALID_STATE; goto fail;}
    e = i2s_channel_enable(rx);
    if (e != ESP_OK) goto fail;
    gpio_set_level(CLOCK_DISABLE, 0);
    /* Drain continuously for 100 ms; do not let DMA overflow during microphone settling. */
    size_t discarded = 0;
    while (discarded < 4800 * FRAME_BYTES) {
        size_t got = 0;
        e = i2s_channel_read(rx, pending, 2048, &got, 1000);
        if (rx_overflow) {e = NATIVE_PDM_ERR_DROPPED_FRAME; goto fail;}
        if (e != ESP_OK || got != 2048) {if (e == ESP_OK) e = ESP_FAIL; goto fail;}
        discarded += got;
    }
    mask = ports;
    memcpy(mapping, order, sizeof mapping);
    channels = (size_t)__builtin_popcount((unsigned)ports);
    pending_bytes = 0;
    return ESP_OK;
fail:
    native_pdm_stop();
    return e;
}
esp_err_t native_pdm_read(int16_t *out, size_t capacity, size_t *frames) {
    if (!rx || !mask) return ESP_ERR_INVALID_STATE;
    if (!out || !frames || capacity < channels) return ESP_ERR_INVALID_ARG;
    *frames = 0;
    if (rx_overflow) {native_pdm_stop(); return NATIVE_PDM_ERR_DROPPED_FRAME;}
    if (!gpio_get_level(FAULT)) {native_pdm_stop(); return ESP_ERR_INVALID_STATE;}
    /* Preserve any incomplete 16-byte DMA frame across reads/timeouts. */
    size_t got = 0;
    size_t request_frames = capacity / channels;
    if (request_frames > 128) request_frames = 128;
    size_t need = request_frames * FRAME_BYTES;
    esp_err_t e = ESP_OK;
    if (pending_bytes < need) {
        e = i2s_channel_read(rx, pending + pending_bytes, need - pending_bytes, &got, 1000);
        pending_bytes += got;
    }
    if (rx_overflow) {native_pdm_stop(); return NATIVE_PDM_ERR_DROPPED_FRAME;}
    size_t complete = pending_bytes / FRAME_BYTES;
    if (complete > request_frames) complete = request_frames;
    size_t dst = 0;
    for (size_t f = 0; f < complete; ++f) {
        for (unsigned p = 0; p < 8; ++p) if (mask & (1U << p)) {
            int16_t sample;
            memcpy(&sample, pending + f * FRAME_BYTES + 2 * mapping[p], sizeof sample);
            out[dst++] = sample;
        }
    }
    size_t used = complete * FRAME_BYTES;
    memmove(pending, pending + used, pending_bytes - used);
    pending_bytes -= used;
    if (rx_overflow) {native_pdm_stop(); return NATIVE_PDM_ERR_DROPPED_FRAME;}
    *frames = complete;
    return complete ? ESP_OK : e;
}
