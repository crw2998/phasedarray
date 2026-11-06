/* Bounded end-to-end bench test: native PDM -> PSRAM -> SD and HTTPS in parallel. */
#include <fcntl.h>
#include <inttypes.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include "broadcast.h"
#include "codec.h"
#include "config.h"
#include "network.h"
#include "storage.h"
#include "native_pdm.h"
#include "driver/gpio.h"
#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_cali_scheme.h"
#include "esp_adc/adc_oneshot.h"
#include "esp_heap_caps.h"
#include "esp_psram.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/task.h"

#define BOOT GPIO_NUM_0
#define MIC_POWER GPIO_NUM_21
#define CLOCK_DISABLE GPIO_NUM_12
#define FAULT GPIO_NUM_47
#define PRODUCER_DONE BIT0
#define SD_DONE BIT1
#define NET_DONE BIT2
#define RATE 48000U
#define FRAME_BYTES 16U

typedef struct {
    broadcast_t queue;
    portMUX_TYPE lock;
    EventGroupHandle_t done;
    stream_config_t config;
    stream_file_t file;
    esp_http_client_handle_t upload;
    char id[33];
    void *sd_scratch, *net_scratch;
    bool finished, abort_requested, capture_ok, sd_written, net_received, source_qualified;
    esp_err_t capture_error, sd_error, net_error;
    uint32_t frames, crc, remote_crc, ring_overruns;
    uint32_t sd_bytes, net_bytes;
    int64_t elapsed_us, max_sd_write_us, max_net_write_us, net_elapsed_us;
} run_t;

static adc_oneshot_unit_handle_t adc;
static adc_cali_handle_t calibration;

static void controls_init(void)
{
    ESP_ERROR_CHECK(gpio_set_level(CLOCK_DISABLE, 1));
    ESP_ERROR_CHECK(gpio_set_level(MIC_POWER, 0));
    gpio_config_t pins = {
        .pin_bit_mask = (1ULL << CLOCK_DISABLE) | (1ULL << MIC_POWER), .mode = GPIO_MODE_OUTPUT,
    };
    ESP_ERROR_CHECK(gpio_config(&pins));
    pins.pin_bit_mask = (1ULL << BOOT) | (1ULL << FAULT);
    pins.mode = GPIO_MODE_INPUT;
    ESP_ERROR_CHECK(gpio_config(&pins));
    const adc_oneshot_unit_init_cfg_t unit = {.unit_id = ADC_UNIT_1};
    ESP_ERROR_CHECK(adc_oneshot_new_unit(&unit, &adc));
    const adc_oneshot_chan_cfg_t channel = {.atten = ADC_ATTEN_DB_12, .bitwidth = ADC_BITWIDTH_DEFAULT};
    ESP_ERROR_CHECK(adc_oneshot_config_channel(adc, ADC_CHANNEL_8, &channel));
    const adc_cali_curve_fitting_config_t config = {
        .unit_id = ADC_UNIT_1, .chan = ADC_CHANNEL_8,
        .atten = ADC_ATTEN_DB_12, .bitwidth = ADC_BITWIDTH_DEFAULT,
    };
    if (adc_cali_create_scheme_curve_fitting(&config, &calibration) != ESP_OK) calibration = NULL;
}

static bool qualified_source(void)
{
    if (!calibration) return false;
    int low = INT_MAX, high = 0;
    for (unsigned i = 0; i < 64; ++i) {
        int raw, mv;
        if (adc_oneshot_read(adc, ADC_CHANNEL_8, &raw) != ESP_OK ||
            adc_cali_raw_to_voltage(calibration, raw, &mv) != ESP_OK) return false;
        if (mv < low) low = mv;
        if (mv > high) high = mv;
        vTaskDelay(1);
    }
    printf("ARRAY NOTE CC calibrated range %d..%d mV; bench gate 380..1000 mV.\n", low, high);
    return low >= 380 && high <= 1000 && gpio_get_level(FAULT);
}

static void producer(void *argument)
{
    run_t *run = argument;
    const uint8_t order[8] = {0,1,2,3,4,5,6,7};
    const uint32_t target = run->config.seconds * RATE;
    /* Main performed fresh calibrated CC and fault checks immediately before
     * starting these tasks. All ring/file/network resources already exist. */
    esp_err_t err = native_pdm_start(0xff, order, run->source_qualified);
    int64_t started = esp_timer_get_time();
    uint32_t frames = 0, crc = 0;
    while (err == ESP_OK && frames < target) {
        portENTER_CRITICAL(&run->lock);
        int16_t *slot = broadcast_reserve(&run->queue);
        bool any_sink = run->queue.enabled[STREAM_SD] || run->queue.enabled[STREAM_NET];
        bool aborted = run->abort_requested;
        if (!slot && any_sink) ++run->ring_overruns;
        portEXIT_CRITICAL(&run->lock);
        if (!slot) {err = ESP_ERR_NO_MEM; break;}
        if (aborted || !gpio_get_level(BOOT)) {err = ESP_ERR_INVALID_STATE; break;}
        unsigned wanted = target - frames;
        if (wanted > STREAM_BLOCK_BYTES / FRAME_BYTES) wanted = STREAM_BLOCK_BYTES / FRAME_BYTES;
        size_t filled = 0;
        while (err == ESP_OK && filled < wanted) {
            if (!gpio_get_level(BOOT)) {err = ESP_ERR_INVALID_STATE; break;}
            if (esp_timer_get_time() - started > ((int64_t)run->config.seconds + 3) * 1000000) {
                err = ESP_ERR_TIMEOUT; break;
            }
            size_t got = 0;
            err = native_pdm_read(slot + filled * 8, (wanted - filled) * 8, &got);
            if (err == ESP_OK && !got) err = ESP_FAIL;
            if (err == ESP_OK) {filled += got; frames += got;}
        }
        if (filled) {
            crc = capture_crc32_update(crc, slot, filled * FRAME_BYTES);
            portENTER_CRITICAL(&run->lock);
            bool published = broadcast_publish(&run->queue, filled * FRAME_BYTES);
            run->frames = frames;
            portEXIT_CRITICAL(&run->lock);
            if (!published) err = ESP_FAIL;
        }
    }
    int64_t elapsed = esp_timer_get_time() - started;
    if (!gpio_get_level(FAULT) && err == ESP_OK) err = ESP_ERR_INVALID_STATE;
    esp_err_t stop = native_pdm_stop();
    if (run->ring_overruns) {
        puts("ARRAY ERROR audio queue full; capture stopped while output tasks drain the queued audio.");
    }
    if (err == ESP_OK) err = stop;
    if (err == ESP_OK && (frames != target ||
        elapsed < (int64_t)run->config.seconds * 900000 ||
        elapsed > (int64_t)run->config.seconds * 1100000)) err = ESP_FAIL;
    portENTER_CRITICAL(&run->lock);
    run->frames = frames;
    run->crc = crc;
    run->elapsed_us = elapsed;
    run->capture_error = err;
    run->capture_ok = err == ESP_OK;
    run->finished = true;
    portEXIT_CRITICAL(&run->lock);
    xEventGroupSetBits(run->done, PRODUCER_DONE);
    vTaskDelete(NULL);
}

static size_t next_block(run_t *run, unsigned sink, void *scratch)
{
    for (;;) {
        size_t length = 0;
        portENTER_CRITICAL(&run->lock);
        const void *data = broadcast_peek(&run->queue, sink, &length);
        bool finished = run->finished;
        portEXIT_CRITICAL(&run->lock);
        if (data) {
            memcpy(scratch, data, length);
            portENTER_CRITICAL(&run->lock);
            broadcast_release(&run->queue, sink);
            portEXIT_CRITICAL(&run->lock);
            return length;
        }
        if (finished) return 0;
        vTaskDelay(1);
    }
}

static void sd_writer(void *argument)
{
    run_t *run = argument;
    bool valid = true;
    size_t length;
    while ((length = next_block(run, STREAM_SD, run->sd_scratch))) {
        int64_t began = esp_timer_get_time();
        valid = stream_file_write(run->file.fd, run->sd_scratch, length);
        int64_t elapsed = esp_timer_get_time() - began;
        portENTER_CRITICAL(&run->lock);
        if (elapsed > run->max_sd_write_us) run->max_sd_write_us = elapsed;
        if (valid) run->sd_bytes += length;
        else broadcast_detach(&run->queue, STREAM_SD);
        portEXIT_CRITICAL(&run->lock);
        if (!valid) break;
    }
    if (fsync(run->file.fd)) valid = false;
    if (close(run->file.fd)) valid = false;
    run->file.fd = -1;
    portENTER_CRITICAL(&run->lock);
    run->sd_written = valid && run->sd_bytes == run->config.seconds * RATE * FRAME_BYTES;
    run->sd_error = run->sd_written ? ESP_OK : ESP_FAIL;
    broadcast_detach(&run->queue, STREAM_SD);
    portEXIT_CRITICAL(&run->lock);
    xEventGroupSetBits(run->done, SD_DONE);
    vTaskDelete(NULL);
}

static void net_writer(void *argument)
{
    run_t *run = argument;
    esp_err_t err = ESP_OK;
    int64_t began_upload = esp_timer_get_time();
    size_t length;
    while ((length = next_block(run, STREAM_NET, run->net_scratch))) {
        int64_t began = esp_timer_get_time();
        err = stream_network_write(run->upload, run->net_scratch, length);
        int64_t elapsed = esp_timer_get_time() - began;
        portENTER_CRITICAL(&run->lock);
        if (elapsed > run->max_net_write_us) run->max_net_write_us = elapsed;
        if (err == ESP_OK) run->net_bytes += length;
        else broadcast_detach(&run->queue, STREAM_NET);
        portEXIT_CRITICAL(&run->lock);
        if (err != ESP_OK) break;
    }
    run->net_elapsed_us = esp_timer_get_time() - began_upload;
    uint32_t expected = run->config.seconds * RATE * FRAME_BYTES;
    uint32_t remote_crc = 0;
    if (err == ESP_OK && run->net_bytes == expected) {
        err = stream_network_end(run->upload, expected, &remote_crc);
    } else {
        esp_http_client_close(run->upload);
        esp_http_client_cleanup(run->upload);
        err = ESP_FAIL;
    }
    run->upload = NULL;
    portENTER_CRITICAL(&run->lock);
    run->remote_crc = remote_crc;
    run->net_received = err == ESP_OK;
    run->net_error = err;
    broadcast_detach(&run->queue, STREAM_NET);
    portEXIT_CRITICAL(&run->lock);
    xEventGroupSetBits(run->done, NET_DONE);
    vTaskDelete(NULL);
}

static void run_test(void)
{
    run_t *run = calloc(1, sizeof *run);
    if (!run) {puts("ARRAY ERROR context_allocation_failed"); return;}
    run->file.fd = -1;
    run->lock = (portMUX_TYPE)portMUX_INITIALIZER_UNLOCKED;
    bool mounted = false;
    esp_err_t err = stream_mount();
    if (err != ESP_OK) goto cleanup;
    mounted = true;
    err = stream_read_config(&run->config);
    if (err != ESP_OK) goto cleanup;
    if (!esp_psram_is_initialized()) {err = ESP_ERR_NO_MEM; goto cleanup;}
    err = stream_wifi_connect(&run->config);
    if (err != ESP_OK) goto cleanup;
    void *memory = heap_caps_malloc(STREAM_BLOCK_BYTES * STREAM_BLOCK_COUNT, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    broadcast_init(&run->queue, memory);
    run->sd_scratch = heap_caps_malloc(STREAM_BLOCK_BYTES, MALLOC_CAP_INTERNAL | MALLOC_CAP_DMA);
    run->net_scratch = heap_caps_malloc(STREAM_BLOCK_BYTES, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    run->done = xEventGroupCreate();
    if (!memory || !run->sd_scratch || !run->net_scratch || !run->done) {err = ESP_ERR_NO_MEM; goto cleanup;}
    err = stream_file_begin(&run->file, run->config.seconds * RATE * FRAME_BYTES);
    if (err != ESP_OK) goto cleanup;
    err = stream_network_begin(&run->config, run->id, &run->upload);
    if (err != ESP_OK) goto cleanup;
    run->source_qualified = qualified_source();
    if (!run->source_qualified) {err = ESP_ERR_INVALID_STATE; goto cleanup;}
    printf("ARRAY E2E BEGIN id=%s seconds=%u folder=%s buffer_bytes=%u\n",
           run->id, run->config.seconds, run->file.directory, STREAM_BLOCK_BYTES * STREAM_BLOCK_COUNT);
    fflush(stdout);
    EventBits_t expected_bits = 0;
    bool tasks_ok = true;
    if (xTaskCreatePinnedToCore(sd_writer, "audio_sd", 6144, run, 8, NULL, 0) == pdPASS) expected_bits |= SD_DONE;
    else tasks_ok = false;
    if (tasks_ok && xTaskCreatePinnedToCore(net_writer, "audio_upload", 8192, run, 6, NULL, 0) == pdPASS) expected_bits |= NET_DONE;
    else tasks_ok = false;
    if (tasks_ok && xTaskCreatePinnedToCore(producer, "audio_capture", 6144, run, 20, NULL, 1) == pdPASS) expected_bits |= PRODUCER_DONE;
    else tasks_ok = false;
    if (!tasks_ok) {
        portENTER_CRITICAL(&run->lock);
        run->finished = true;
        run->capture_error = ESP_ERR_NO_MEM;
        portEXIT_CRITICAL(&run->lock);
    }
    int64_t began = esp_timer_get_time(), last_report = began;
    uint32_t last_net_bytes = 0;
    bool timeout_reported = false;
    while (expected_bits && (xEventGroupWaitBits(run->done, expected_bits, pdFALSE, pdTRUE, pdMS_TO_TICKS(1000)) & expected_bits) != expected_bits) {
        int64_t now = esp_timer_get_time();
        if (now - last_report >= 5000000) {
            portENTER_CRITICAL(&run->lock);
            uint32_t frames = run->frames, sd_bytes = run->sd_bytes, net_bytes = run->net_bytes;
            uint32_t sd_backlog = run->queue.enabled[STREAM_SD] ? run->queue.produced - run->queue.consumed[STREAM_SD] : 0;
            uint32_t net_backlog = run->queue.enabled[STREAM_NET] ? run->queue.produced - run->queue.consumed[STREAM_NET] : 0;
            portEXIT_CRITICAL(&run->lock);
            printf("ARRAY E2E progress frames=%" PRIu32 " sd_bytes=%" PRIu32 " net_bytes=%" PRIu32
                   " pending_blocks_sd=%" PRIu32 " pending_blocks_net=%" PRIu32 " net_Bps=%" PRIu32 " required_Bps=768000\n",
                   frames, sd_bytes, net_bytes, sd_backlog, net_backlog,
                   (uint32_t)((uint64_t)(net_bytes - last_net_bytes) * 1000000 / (now - last_report)));
            last_net_bytes = net_bytes;
            last_report = now;
        }
        if (!timeout_reported && now - began > ((int64_t)run->config.seconds + 90) * 1000000) {
            portENTER_CRITICAL(&run->lock);
            run->abort_requested = true;
            portEXIT_CRITICAL(&run->lock);
            gpio_set_level(CLOCK_DISABLE, 1);
            gpio_set_level(MIC_POWER, 0);
            puts("ARRAY ERROR worker_timeout; power and clocks OFF; waiting for storage/network to return.");
            timeout_reported = true;
        }
    }
    /* All workers have stopped accessing their ring slots, files and sockets. */
    if (run->file.fd >= 0) {close(run->file.fd); run->file.fd = -1;}
    if (run->upload) {esp_http_client_close(run->upload); esp_http_client_cleanup(run->upload); run->upload = NULL;}
    bool sd_verified = false, upload_verified = false;
    if (run->capture_ok && run->sd_written) {
        puts("ARRAY NOTE capture stopped; verifying SD PCM CRC by reading the file back...");
        sd_verified = stream_file_verify(&run->file, run->frames * FRAME_BYTES, run->crc,
                                         run->sd_scratch, STREAM_BLOCK_BYTES);
    }
    char metrics[640];
    snprintf(metrics, sizeof metrics,
             "{\"elapsed_us\":%" PRId64 ",\"ring_overruns\":%" PRIu32 ",\"sd_high_water_bytes\":%" PRIu32
             ",\"net_high_water_bytes\":%" PRIu32 ",\"max_sd_write_us\":%" PRId64 ",\"max_net_write_us\":%" PRId64
             ",\"sd_bytes\":%" PRIu32 ",\"net_bytes\":%" PRIu32 ",\"capture_error\":%d,\"sd_error\":%d,\"net_error\":%d,\"sys_evt_min_free_bytes\":%u"
             ",\"net_elapsed_us\":%" PRId64 ",\"net_average_Bps\":%" PRIu32 "}",
             run->elapsed_us, run->ring_overruns, run->queue.high_water[STREAM_SD] * STREAM_BLOCK_BYTES,
             run->queue.high_water[STREAM_NET] * STREAM_BLOCK_BYTES, run->max_sd_write_us, run->max_net_write_us,
             run->sd_bytes, run->net_bytes, run->capture_error, run->sd_error, run->net_error,
             stream_wifi_event_stack_free(), run->net_elapsed_us,
             run->net_elapsed_us > 0 ? (uint32_t)((uint64_t)run->net_bytes * 1000000 / run->net_elapsed_us) : 0);
    if (sd_verified) {
        char metadata[1536];
        snprintf(metadata, sizeof metadata,
                 "{\"protocol\":1,\"mode\":\"sd_wifi_stream\",\"sample_rate\":48000,\"slots\":8,\"bits\":16,"
                 "\"mapping\":\"unverified\",\"capture_id\":\"%s\",\"frames\":%" PRIu32 ",\"bytes\":%" PRIu32
                 ",\"crc32\":%" PRIu32 ",\"elapsed_us\":%" PRId64 ",\"readback_verified\":true,"
                 "\"upload_crc_matches\":%s,\"metrics\":%s}\n",
                 run->id, run->frames, run->frames * FRAME_BYTES, run->crc, run->elapsed_us,
                 (run->net_received && run->remote_crc == run->crc) ? "true" : "false", metrics);
        sd_verified = stream_file_publish(&run->file, metadata);
    }
    if (run->id[0]) {
        bool acknowledged = stream_network_finish(&run->config, run->id, run->frames,
                                                  run->crc, run->capture_ok, sd_verified, metrics);
        upload_verified = acknowledged && run->net_received && run->remote_crc == run->crc && run->capture_ok;
    }
    stream_wifi_stop();
    esp_err_t unmount = stream_unmount();
    mounted = false;
    bool success = run->capture_ok && sd_verified && upload_verified && unmount == ESP_OK && !timeout_reported;
    printf("ARRAY E2E %s id=%s frames=%" PRIu32 " crc32=%" PRIu32 " sd_verified=%u upload_verified=%u card_unmounted=%u\n",
           success ? "DONE" : "FAIL", run->id, run->frames, run->crc,
           sd_verified, upload_verified, unmount == ESP_OK);
    printf("ARRAY E2E METRICS %s\n", metrics);
    if (sd_verified) printf("ARRAY NOTE local file %s/AUDIO.WAV\n", run->file.directory);
    err = success ? ESP_OK : ESP_FAIL;

cleanup:
    gpio_set_level(CLOCK_DISABLE, 1);
    gpio_set_level(MIC_POWER, 0);
    if (run->file.fd >= 0) close(run->file.fd);
    if (run->upload) {esp_http_client_close(run->upload); esp_http_client_cleanup(run->upload);}
    stream_wifi_stop();
    if (mounted) stream_unmount();
    if (run->done) vEventGroupDelete(run->done);
    heap_caps_free(run->queue.memory);
    heap_caps_free(run->sd_scratch);
    heap_caps_free(run->net_scratch);
    memset(&run->config, 0, sizeof run->config);
    free(run);
    if (err != ESP_OK) printf("ARRAY ERROR end_to_end_test name=%s; power_and_clocks_off\n", esp_err_to_name(err));
}

void app_main(void)
{
    controls_init();
    setvbuf(stdout, NULL, _IONBF, 0);
    printf("\nARRAY READY stream_bringup PSRAM=%zu; power_and_clocks_off\n", esp_psram_get_size());
    printf("ARRAY NOTE sys_evt configured stack=%u bytes\n", CONFIG_ESP_SYSTEM_EVENT_TASK_STACK_SIZE);
    puts("ARRAY NOTE SD root CONFIG.TXT contains Wi-Fi/HTTPS settings and seconds=1..300.");
    puts("ARRAY NOTE short BOOT press/release starts test; BOOT during capture aborts.");
    bool pressed = false, ignore_until_release = false;
    int64_t pressed_at = 0;
    for (;;) {
        if (ignore_until_release) {
            if (gpio_get_level(BOOT)) ignore_until_release = false;
        } else if (!gpio_get_level(BOOT)) {
            if (!pressed) {pressed = true; pressed_at = esp_timer_get_time();}
        } else if (pressed) {
            pressed = false;
            int64_t duration = esp_timer_get_time() - pressed_at;
            if (duration >= 150000 && duration <= 1500000) {
                run_test();
                ignore_until_release = true;
            }
        }
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}
