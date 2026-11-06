#include "sd_save.h"
#include "wav_store.h"
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include "driver/gpio.h"
#include "driver/sdmmc_host.h"
#include "esp_heap_caps.h"
#include "esp_vfs_fat.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdmmc_cmd.h"

#define MOUNT_POINT "/sdcard"
#define SD_CD GPIO_NUM_48
#define SCRATCH_BYTES (16U * 1024U)
static sdmmc_card_t *mounted_card;

esp_err_t sd_save_mount(void)
{
    if (mounted_card) return ESP_ERR_INVALID_STATE;
    const gpio_config_t detect = {
        .pin_bit_mask = 1ULL << SD_CD,
        .mode = GPIO_MODE_INPUT,
    };
    esp_err_t err = gpio_config(&detect);
    if (err != ESP_OK) {
        printf("ARRAY ERROR sd_card_detect_init_failed name=%s\n", esp_err_to_name(err));
        return err;
    }
    if (gpio_get_level(SD_CD)) {
        puts("ARRAY ERROR sd_no_card; GPIO48 is high. Insert a FAT32 card with power off.");
        return ESP_ERR_NOT_FOUND;
    }
    sdmmc_host_t host = SDMMC_HOST_DEFAULT();
    host.max_freq_khz = SDMMC_FREQ_DEFAULT; /* 20 MHz, 3.3 V; no UHS switching. */
    sdmmc_slot_config_t slot = SDMMC_SLOT_CONFIG_DEFAULT();
    slot.width = 4;
    slot.clk = GPIO_NUM_39;
    slot.cmd = GPIO_NUM_38;
    slot.d0 = GPIO_NUM_40;
    slot.d1 = GPIO_NUM_41;
    slot.d2 = GPIO_NUM_42;
    slot.d3 = GPIO_NUM_8;
    slot.gpio_cd = SD_CD;
    const esp_vfs_fat_sdmmc_mount_config_t config = {
        .format_if_mount_failed = false,
        .max_files = 3,
        .allocation_unit_size = 16 * 1024,
    };
    puts("ARRAY NOTE SD mounting: 4-bit SDMMC, 20 MHz; automatic formatting disabled.");
    err = esp_vfs_fat_sdmmc_mount(MOUNT_POINT, &host, &slot, &config, &mounted_card);
    if (err != ESP_OK) {
        mounted_card = NULL;
        printf("ARRAY ERROR sd_mount_failed code=0x%x name=%s; check FAT32/MBR and card seating.\n",
               (unsigned)err, esp_err_to_name(err));
        return err;
    }
    sdmmc_card_print_info(stdout, mounted_card);
    puts("ARRAY NOTE SD mounted; audio capture remains in PSRAM until clocks are stopped.");
    return ESP_OK;
}

static void storage_yield(void)
{
    vTaskDelay(1);
}

esp_err_t sd_save_recording(const int16_t *pcm, size_t frames, uint32_t capture_id,
                           uint32_t crc, int64_t elapsed_us, char folder[9])
{
    if (!mounted_card) return ESP_ERR_INVALID_STATE;
    void *scratch = heap_caps_malloc(SCRATCH_BYTES, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
    if (!scratch) {
        puts("ARRAY ERROR sd_scratch_allocation_failed; recording retained for USB download.");
        return ESP_ERR_NO_MEM;
    }
    puts("ARRAY NOTE SD saving WAV, then closing/reopening for CRC verification...");
    int result = wav_store_save(MOUNT_POINT, pcm, frames, capture_id, crc, elapsed_us,
                                scratch, SCRATCH_BYTES, storage_yield, folder);
    int saved_errno = errno;
    heap_caps_free(scratch);
    if (result) {
        printf("ARRAY ERROR sd_save_failed errno=%d reason=%s; recording retained for USB download.\n",
               saved_errno, strerror(saved_errno));
        return ESP_FAIL;
    }
    puts("ARRAY NOTE SD WAV header, length and PCM CRC verified; INFO.TXT saved.");
    return ESP_OK;
}

esp_err_t sd_save_unmount(void)
{
    if (!mounted_card) return ESP_ERR_INVALID_STATE;
    esp_err_t err = esp_vfs_fat_sdcard_unmount(MOUNT_POINT, mounted_card);
    mounted_card = NULL;
    if (err != ESP_OK) {
        printf("ARRAY ERROR sd_unmount_failed name=%s\n", esp_err_to_name(err));
    }
    return err;
}
