/* First-stage diagnostics for controller E7 / ESP32-S3-WROOM-1-N16R8.
 * This application never enables microphone power, clocks, Wi-Fi or SD.
 */
#include <inttypes.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_cali_scheme.h"
#include "esp_adc/adc_oneshot.h"
#include "esp_err.h"
#include "esp_heap_caps.h"
#include "esp_psram.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define MIC_POWER GPIO_NUM_21
#define CLOCK_DISABLE GPIO_NUM_12
#define POWER_FAULT GPIO_NUM_47
#define CC_CHANNEL ADC_CHANNEL_8 /* ADC1 channel 8 is GPIO9. */
#define CC_ATTEN ADC_ATTEN_DB_12

static adc_oneshot_unit_handle_t adc;
static adc_cali_handle_t calibration;
static i2c_master_bus_handle_t i2c;

static void controls_off(void)
{
    /* Set output latches before enabling their drivers; retain board pull states. */
    ESP_ERROR_CHECK(gpio_set_level(CLOCK_DISABLE, 1));
    ESP_ERROR_CHECK(gpio_set_level(MIC_POWER, 0));
    const gpio_config_t outputs = {
        .pin_bit_mask = (1ULL << CLOCK_DISABLE) | (1ULL << MIC_POWER),
        .mode = GPIO_MODE_OUTPUT,
    };
    ESP_ERROR_CHECK(gpio_config(&outputs));
    const gpio_config_t fault = {
        .pin_bit_mask = 1ULL << POWER_FAULT,
        .mode = GPIO_MODE_INPUT,
    };
    ESP_ERROR_CHECK(gpio_config(&fault));
}

static void psram_test(void)
{
    if (!esp_psram_is_initialized()) {
        puts("PSRAM FAIL: initialization failed; diagnostics will continue.");
        return;
    }
    const size_t total = esp_psram_get_size();
    printf("PSRAM detected: %zu bytes (expected 8388608).\n", total);
    const size_t bytes = 1024 * 1024;
    volatile uint32_t *memory = heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!memory) {
        puts("PSRAM FAIL: could not allocate 1 MiB test region.");
        return;
    }
    bool ok = true;
    /* Region exceeds the CPU cache. Test an address-dependent pattern and its
     * complement; this is a spot check, not exhaustive memory qualification. */
    for (unsigned pass = 0; pass < 2 && ok; ++pass) {
        for (size_t n = 0; n < bytes / sizeof(*memory); ++n) {
            uint32_t pattern = ((uint32_t)n * UINT32_C(0x9e3779b1)) ^ UINT32_C(0xa55a1234);
            memory[n] = pass ? ~pattern : pattern;
        }
        for (size_t n = 0; n < bytes / sizeof(*memory); ++n) {
            uint32_t pattern = ((uint32_t)n * UINT32_C(0x9e3779b1)) ^ UINT32_C(0xa55a1234);
            uint32_t expected = pass ? ~pattern : pattern;
            uint32_t actual = memory[n];
            if (actual != expected) {
                printf("PSRAM FAIL: word %zu, expected %08" PRIx32 ", got %08" PRIx32 ".\n",
                       n, expected, actual);
                ok = false;
                break;
            }
        }
        vTaskDelay(1);
    }
    heap_caps_free((void *)memory);
    printf("PSRAM 1 MiB pattern test: %s.\n", ok ? "PASS" : "FAIL");
}

static void adc_init(void)
{
    const adc_oneshot_unit_init_cfg_t unit = {.unit_id = ADC_UNIT_1};
    ESP_ERROR_CHECK(adc_oneshot_new_unit(&unit, &adc));
    const adc_oneshot_chan_cfg_t channel = {
        .atten = CC_ATTEN,
        .bitwidth = ADC_BITWIDTH_DEFAULT,
    };
    ESP_ERROR_CHECK(adc_oneshot_config_channel(adc, CC_CHANNEL, &channel));
    const adc_cali_curve_fitting_config_t config = {
        .unit_id = ADC_UNIT_1,
        .chan = CC_CHANNEL,
        .atten = CC_ATTEN,
        .bitwidth = ADC_BITWIDTH_DEFAULT,
    };
    esp_err_t err = adc_cali_create_scheme_curve_fitting(&config, &calibration);
    if (err != ESP_OK) {
        calibration = NULL;
        printf("CC calibration unavailable: %s. Raw counts only; do not infer source current.\n",
               esp_err_to_name(err));
    }
}

static void cc_report(void)
{
    int raw_sum = 0, mv_sum = 0, minimum = INT_MAX, maximum = 0;
    bool calibrated = calibration != NULL;
    for (unsigned n = 0; n < 64; ++n) {
        int raw;
        esp_err_t err = adc_oneshot_read(adc, CC_CHANNEL, &raw);
        if (err != ESP_OK) {
            printf("CC read FAIL: %s.\n", esp_err_to_name(err));
            return;
        }
        raw_sum += raw;
        if (raw < minimum) minimum = raw;
        if (raw > maximum) maximum = raw;
        if (calibrated) {
            int mv;
            err = adc_cali_raw_to_voltage(calibration, raw, &mv);
            if (err == ESP_OK) mv_sum += mv;
            else calibrated = false;
        }
        vTaskDelay(1);
    }
    printf("USB CC sense GPIO9: raw=%d, range=%d..%d", raw_sum / 64, minimum, maximum);
    if (calibrated) printf(", calibrated=%d mV", mv_sum / 64);
    puts(". Microphone power remains OFF.");
}

static void pressure_id(void)
{
    if (!i2c) return;
    const i2c_device_config_t device = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = 0x77,
        .scl_speed_hz = 100000,
    };
    i2c_master_dev_handle_t bmp;
    esp_err_t err = i2c_master_bus_add_device(i2c, &device, &bmp);
    if (err != ESP_OK) {
        printf("BMP388 device setup FAIL: %s.\n", esp_err_to_name(err));
        return;
    }
    const uint8_t reg = 0x00;
    uint8_t id = 0;
    err = i2c_master_transmit_receive(bmp, &reg, sizeof(reg), &id, sizeof(id), 100);
    if (err == ESP_OK) {
        printf("Pressure sensor 0x77 CHIP_ID=0x%02x: %s.\n", id,
               id == 0x50 ? "PASS (BMP388)" : "UNEXPECTED (BMP388 should report 0x50)");
    } else {
        printf("Pressure sensor 0x77 read FAIL: %s.\n", esp_err_to_name(err));
    }
    ESP_ERROR_CHECK(i2c_master_bus_rm_device(bmp));
}

void app_main(void)
{
    controls_off();
    puts("\nPhasedarray controller E7 diagnostics, stage 1");
    puts("GPIO21=0: microphone power OFF. GPIO12=1: microphone clocks DISABLED.");
    puts("No microphone enable, PDM capture, SD writes or Wi-Fi in this image.");
    psram_test();
    adc_init();
    const i2c_master_bus_config_t bus = {
        .i2c_port = I2C_NUM_0,
        .sda_io_num = GPIO_NUM_1,
        .scl_io_num = GPIO_NUM_2,
        .clk_source = I2C_CLK_SRC_DEFAULT,
        .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = false, /* External board pull-ups. */
    };
    esp_err_t err = i2c_new_master_bus(&bus, &i2c);
    if (err != ESP_OK) {
        i2c = NULL;
        printf("I2C bus setup FAIL: %s.\n", esp_err_to_name(err));
    }
    puts("CC schematic nominal values: default ~210 mV, 1.5 A ~460 mV, 3 A ~840 mV.");
    puts("These are reference values, not qualified detection thresholds.");
    for (;;) {
        cc_report();
        pressure_id();
        printf("Power-switch /FAULT GPIO47=%d (informational while disabled).\n",
               gpio_get_level(POWER_FAULT));
        puts("Measure TP2/TP25 ~3.3 V; TP3/TP5 should remain ~0 V.\n");
        vTaskDelay(pdMS_TO_TICKS(5000));
    }
}
