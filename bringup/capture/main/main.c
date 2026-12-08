/* Short, explicitly requested bench captures. SD image saves after acquisition.
 * Slot numbers describe DMA word positions, not yet-calibrated physical ports.
 */
#include <errno.h>
#include <inttypes.h>
#include <limits.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include "driver/gpio.h"
#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_cali_scheme.h"
#include "esp_adc/adc_oneshot.h"
#include "esp_heap_caps.h"
#include "esp_psram.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "native_pdm.h"
#include "codec.h"

#ifndef ARRAY_CAPTURE_SD
#define ARRAY_CAPTURE_SD 0
#endif
#if ARRAY_CAPTURE_SD
#include "sd_save.h"
#endif

#define RATE 48000U
#define SLOTS 8U
#define MAX_SECONDS 5U
#define CHUNK_BYTES 768U
#define BOOT GPIO_NUM_0
#define MIC_POWER GPIO_NUM_21
#define CLOCK_DISABLE GPIO_NUM_12
#define FAULT GPIO_NUM_47
#define CC_CHANNEL ADC_CHANNEL_8
/* Bench interlock used with the stage-1 source checked in both orientations.
 * This is intentionally not a complete USB-C source-current policy. */
#define CC_MIN_MV 380
#define CC_MAX_MV 1000

static adc_oneshot_unit_handle_t adc;
static adc_cali_handle_t calibration;
static int16_t *recording;
static size_t recorded_frames;
static uint32_t capture_id, recording_crc;
static int64_t elapsed_us;
static bool ignore_boot_until_released;

static void safe_controls_init(void)
{
    ESP_ERROR_CHECK(gpio_set_level(CLOCK_DISABLE, 1));
    ESP_ERROR_CHECK(gpio_set_level(MIC_POWER, 0));
    gpio_config_t config = {
        .pin_bit_mask = (1ULL << CLOCK_DISABLE) | (1ULL << MIC_POWER),
        .mode = GPIO_MODE_OUTPUT,
    };
    ESP_ERROR_CHECK(gpio_config(&config));
    config.pin_bit_mask = (1ULL << BOOT) | (1ULL << FAULT);
    config.mode = GPIO_MODE_INPUT;
    ESP_ERROR_CHECK(gpio_config(&config));
}

static void adc_init(void)
{
    const adc_oneshot_unit_init_cfg_t unit = {.unit_id = ADC_UNIT_1};
    ESP_ERROR_CHECK(adc_oneshot_new_unit(&unit, &adc));
    const adc_oneshot_chan_cfg_t channel = {
        .atten = ADC_ATTEN_DB_12, .bitwidth = ADC_BITWIDTH_DEFAULT,
    };
    ESP_ERROR_CHECK(adc_oneshot_config_channel(adc, CC_CHANNEL, &channel));
    const adc_cali_curve_fitting_config_t config = {
        .unit_id = ADC_UNIT_1, .chan = CC_CHANNEL,
        .atten = ADC_ATTEN_DB_12, .bitwidth = ADC_BITWIDTH_DEFAULT,
    };
    esp_err_t err = adc_cali_create_scheme_curve_fitting(&config, &calibration);
    if (err != ESP_OK) {
        calibration = NULL;
        printf("ARRAY NOTE ADC calibration unavailable: %s; capture will be refused.\n",
               esp_err_to_name(err));
    }
}

static bool source_allows_capture(void)
{
    if (!calibration) return false;
    int low = INT_MAX, high = 0;
    for (unsigned n = 0; n < 64; ++n) {
        int raw, mv;
        if (adc_oneshot_read(adc, CC_CHANNEL, &raw) != ESP_OK ||
            adc_cali_raw_to_voltage(calibration, raw, &mv) != ESP_OK) return false;
        if (mv < low) low = mv;
        if (mv > high) high = mv;
        vTaskDelay(1);
    }
    printf("ARRAY NOTE CC calibrated range %d..%d mV; bench gate %d..%d mV.\n",
           low, high, CC_MIN_MV, CC_MAX_MV);
    return low >= CC_MIN_MV && high <= CC_MAX_MV;
}

static void info(void)
{
    printf("ARRAY INFO {\"protocol\":1,\"sample_rate\":%u,\"slots\":%u,"
           "\"bits\":16,\"clock_hz_nominal\":3072000,\"mapping\":\"unverified\","
           "\"max_seconds\":%u,\"chunk_bytes\":%u,\"capture_id\":%" PRIu32 ","
           "\"frames\":%zu,\"bytes\":%zu,\"crc32\":%" PRIu32 ",\"elapsed_us\":%" PRId64
#if ARRAY_CAPTURE_SD
           ",\"sd_save\":true"
#endif
           "}\n",
           RATE, SLOTS, MAX_SECONDS, CHUNK_BYTES, capture_id, recorded_frames,
           recorded_frames * SLOTS * sizeof(int16_t), recording_crc, elapsed_us);
}

static void levels(void)
{
    for (unsigned slot = 0; slot < SLOTS; ++slot) {
        int64_t sum = 0, squares = 0;
        int minimum = INT16_MAX, maximum = INT16_MIN;
        unsigned clipped = 0;
        for (size_t frame = 0; frame < recorded_frames; ++frame) {
            int32_t value = recording[frame * SLOTS + slot];
            sum += value;
            squares += (int64_t)value * value;
            if (value < minimum) minimum = value;
            if (value > maximum) maximum = value;
            if (value == INT16_MIN || value == INT16_MAX) ++clipped;
        }
        const double dc = (double)sum / recorded_frames;
        double variance = (double)squares / recorded_frames - dc * dc;
        if (variance < 0) variance = 0;
        printf("ARRAY SLOT %u min=%d max=%d dc=%.1f ac_rms=%.1f clipped=%u\n",
               slot, minimum, maximum, dc, sqrt(variance), clipped);
        vTaskDelay(1); /* Let idle run during post-capture PSRAM scans. */
    }
}

static void record_audio(unsigned seconds)
{
    if (seconds < 1 || seconds > MAX_SECONDS) {
        puts("ARRAY ERROR seconds_must_be_1_to_5");
        return;
    }
    /* Invalidate the old recording before attempting a replacement. */
    recorded_frames = 0;
    elapsed_us = 0;
    recording_crc = 0;
    heap_caps_free(recording);
    recording = NULL;
    ++capture_id;
    ignore_boot_until_released = true;
    if (!esp_psram_is_initialized()) {
        puts("ARRAY ERROR PSRAM_not_initialized");
        return;
    }
    const bool qualified = source_allows_capture();
    if (!qualified || !gpio_get_level(FAULT)) {
        puts("ARRAY ERROR CC_gate_or_power_fault");
        return;
    }
    const size_t target_frames = (size_t)seconds * RATE;
    recording = heap_caps_malloc(target_frames * SLOTS * sizeof(int16_t),
                                 MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!recording) {
        puts("ARRAY ERROR recording_allocation_failed");
        return;
    }
    /* Identity permutation deliberately exposes DMA slot order for calibration.
     * No assertion is made that ports 1A..4B already correspond to slots 0..7. */
    const uint8_t raw_order[SLOTS] = {0,1,2,3,4,5,6,7};
    printf("ARRAY BEGIN %" PRIu32 " %u\n", capture_id, seconds);
    fflush(stdout);
    esp_err_t err = native_pdm_start(0xff, raw_order, qualified);
    const int64_t started = esp_timer_get_time();
    size_t frames = 0;
    /* No console output or ADC/sensor work while DMA is running. The existing
     * component detects receive overflow and checks the power fault each read. */
    while (err == ESP_OK && frames < target_frames) {
        if (!gpio_get_level(BOOT)) {err = ESP_FAIL; break;}
        if (esp_timer_get_time() - started > ((int64_t)seconds + 2) * 1000000) {
            err = ESP_ERR_TIMEOUT;
            break;
        }
        size_t got = 0;
        err = native_pdm_read(recording + frames * SLOTS,
                              (target_frames - frames) * SLOTS, &got);
        if (err == ESP_OK && !got) err = ESP_FAIL;
        frames += got;
    }
    elapsed_us = esp_timer_get_time() - started;
    if (!gpio_get_level(FAULT) && err == ESP_OK) err = ESP_ERR_INVALID_STATE;
    const esp_err_t stop_err = native_pdm_stop();
    if (stop_err != ESP_OK && err == ESP_OK) err = stop_err;
    /* Catch gross frame-format/rate mistakes. This wall-clock check is not a
     * precision sample-rate or interchannel-phase qualification. */
    if (err == ESP_OK && (elapsed_us < (int64_t)seconds * 900000 ||
                         elapsed_us > (int64_t)seconds * 1100000)) err = ESP_FAIL;
    if (err != ESP_OK || frames != target_frames) {
        heap_caps_free(recording);
        recording = NULL;
        printf("ARRAY ERROR capture_invalid code=0x%x name=%s frames=%zu/%zu elapsed_us=%" PRId64 "; "
               "power_and_clocks_off\n", (unsigned)err, esp_err_to_name(err), frames, target_frames, elapsed_us);
        return;
    }
    recorded_frames = frames;
    recording_crc = capture_crc32(recording, recorded_frames * SLOTS * sizeof(int16_t));
    vTaskDelay(1);
    puts("ARRAY NOTE capture_complete; microphone power and clocks OFF.");
    levels();
    info();
    printf("ARRAY DONE %" PRIu32 "\n", capture_id);
}

#if ARRAY_CAPTURE_SD
static void sd_operation(bool take_recording)
{
    ignore_boot_until_released = true;
    if (!take_recording && !recorded_frames) {
        puts("ARRAY ERROR no_retained_recording; use record_sd first");
        return;
    }
    /* Fail before powering microphones if the card cannot be mounted. No SD
     * transfers are made while record_audio drains the PDM DMA descriptors. */
    if (sd_save_mount() != ESP_OK) return;
    if (take_recording) record_audio(5);
    char folder[9] = {0};
    esp_err_t saved = ESP_FAIL;
    if (recorded_frames) {
        saved = sd_save_recording(recording, recorded_frames, capture_id,
                                  recording_crc, elapsed_us, folder);
    }
    const esp_err_t unmounted = sd_save_unmount();
    if (saved == ESP_OK && unmounted == ESP_OK) {
        printf("ARRAY SD DONE %s/AUDIO.WAV frames=%zu pcm_bytes=%zu crc32=%" PRIu32
               " verified=1; card_unmounted\n", folder, recorded_frames,
               recorded_frames * SLOTS * sizeof(int16_t), recording_crc);
    }
}
#endif

static void send_chunk(unsigned offset)
{
    const size_t total = recorded_frames * SLOTS * sizeof(int16_t);
    if (!recorded_frames || offset >= total || offset % CHUNK_BYTES) {
        puts("ARRAY ERROR invalid_or_unavailable_chunk");
        return;
    }
    size_t length = total - offset;
    if (length > CHUNK_BYTES) length = CHUNK_BYTES;
    char encoded[4 * ((CHUNK_BYTES + 2) / 3) + 1];
    capture_base64((const uint8_t *)recording + offset, length, encoded);
    printf("ARRAY DATA %" PRIu32 " %u %s\n", capture_id, offset, encoded);
}

static void command(const char *line)
{
    unsigned value;
    char extra;
    if (!strcmp(line, "info")) info();
#if ARRAY_CAPTURE_SD
    else if (!strcmp(line, "record_sd")) sd_operation(true);
    else if (!strcmp(line, "save")) sd_operation(false);
#endif
    else if (sscanf(line, "record %u %c", &value, &extra) == 1) record_audio(value);
    else if (sscanf(line, "get %u %c", &value, &extra) == 1) send_chunk(value);
    else if (!strcmp(line, "off")) {
        native_pdm_stop();
        puts("ARRAY NOTE microphone power and clocks OFF.");
    } else puts("ARRAY ERROR command_use_info_record_SECONDS_get_OFFSET_or_off"
#if ARRAY_CAPTURE_SD
                "_record_sd_or_save"
#endif
    );
}

void app_main(void)
{
    safe_controls_init();
    setvbuf(stdout, NULL, _IONBF, 0);
    adc_init();
    printf("\nARRAY READY "
#if ARRAY_CAPTURE_SD
           "sd_capture_bringup"
#else
           "capture_bringup"
#endif
           " PSRAM=%zu bytes; power_and_clocks_off\n",
           esp_psram_get_size());
#if ARRAY_CAPTURE_SD
    puts("ARRAY NOTE short BOOT press (0.15..1.5 s) records 5 seconds and saves to SD; hold during capture to abort.");
    puts("ARRAY NOTE FAT32 card; no automatic format. Wait for ARRAY SD DONE before powering off.");
#else
    puts("ARRAY NOTE short BOOT press (0.15..1.5 s) records 3 seconds; hold during capture to abort.");
#endif
    puts("ARRAY NOTE first test: one mic on 1A; unpopulated slots are invalid, not silence references.");
    info();
    char line[64];
    size_t used = 0;
    bool discard = false, pressed = false;
    int64_t pressed_at = 0;
    for (;;) {
        char input[64];
        const ssize_t count = read(STDIN_FILENO, input, sizeof(input));
        for (ssize_t n = 0; n < count; ++n) {
            if (input[n] == '\r' || input[n] == '\n') {
                if (discard) puts("ARRAY ERROR command_too_long");
                else if (used) {line[used] = '\0'; command(line);}
                used = 0;
                discard = false;
            } else if (used < sizeof(line) - 1 && !discard) line[used++] = input[n];
            else discard = true;
        }
        const int64_t now = esp_timer_get_time();
        if (ignore_boot_until_released) {
            pressed = false;
            if (gpio_get_level(BOOT)) ignore_boot_until_released = false;
        } else if (!gpio_get_level(BOOT)) {
            if (!pressed) {pressed = true; pressed_at = now;}
        } else if (pressed) {
            pressed = false;
            if (now - pressed_at >= 150000 && now - pressed_at <= 1500000) {
#if ARRAY_CAPTURE_SD
                sd_operation(true);
#else
                record_audio(3);
#endif
            }
        }
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}
