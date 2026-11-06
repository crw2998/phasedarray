#include "storage.h"
#include "codec.h"
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include "driver/gpio.h"
#include "driver/sdmmc_host.h"
#include "esp_vfs_fat.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdmmc_cmd.h"

static sdmmc_card_t *card;

esp_err_t stream_mount(void)
{
    const gpio_config_t detect = {.pin_bit_mask = 1ULL << GPIO_NUM_48, .mode = GPIO_MODE_INPUT};
    esp_err_t err = gpio_config(&detect);
    if (err != ESP_OK) return err;
    if (gpio_get_level(GPIO_NUM_48)) return ESP_ERR_NOT_FOUND;
    sdmmc_host_t host = SDMMC_HOST_DEFAULT();
    host.max_freq_khz = SDMMC_FREQ_DEFAULT;
    sdmmc_slot_config_t slot = SDMMC_SLOT_CONFIG_DEFAULT();
    slot.width = 4;
    slot.clk = GPIO_NUM_39; slot.cmd = GPIO_NUM_38;
    slot.d0 = GPIO_NUM_40; slot.d1 = GPIO_NUM_41; slot.d2 = GPIO_NUM_42; slot.d3 = GPIO_NUM_8;
    slot.gpio_cd = GPIO_NUM_48;
    const esp_vfs_fat_sdmmc_mount_config_t config = {.format_if_mount_failed = false, .max_files = 4};
    err = esp_vfs_fat_sdmmc_mount("/sdcard", &host, &slot, &config, &card);
    if (err == ESP_OK) sdmmc_card_print_info(stdout, card);
    return err;
}

esp_err_t stream_unmount(void)
{
    if (!card) return ESP_ERR_INVALID_STATE;
    esp_err_t err = esp_vfs_fat_sdcard_unmount("/sdcard", card);
    card = NULL;
    return err;
}

static void put16(uint8_t *p, uint16_t n) {p[0] = n; p[1] = n >> 8;}
static void put32(uint8_t *p, uint32_t n) {put16(p, n); put16(p + 2, n >> 16);}

bool stream_file_write(int fd, const void *data, size_t bytes)
{
    const uint8_t *p = data;
    while (bytes) {
        ssize_t n = write(fd, p, bytes);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return false;
        p += n; bytes -= n;
    }
    return true;
}

esp_err_t stream_file_begin(stream_file_t *file, uint32_t bytes)
{
    memset(file, 0, sizeof *file);
    file->fd = -1;
    unsigned index;
    for (index = 1; index <= 99999; ++index) {
        snprintf(file->directory, sizeof file->directory, "/sdcard/REC%05u", index);
        if (mkdir(file->directory, 0777) == 0) break;
        if (errno != EEXIST) return ESP_FAIL;
        if (index % 100 == 0) vTaskDelay(1);
    }
    if (index > 99999) return ESP_ERR_NO_MEM;
    snprintf(file->temporary, sizeof file->temporary, "%s/AUDIO.TMP", file->directory);
    snprintf(file->final, sizeof file->final, "%s/AUDIO.WAV", file->directory);
    uint8_t *h = file->header;
    memcpy(h, "RIFF", 4); put32(h + 4, bytes + 36);
    memcpy(h + 8, "WAVEfmt ", 8); put32(h + 16, 16);
    put16(h + 20, 1); put16(h + 22, 8); put32(h + 24, 48000);
    put32(h + 28, 768000); put16(h + 32, 16); put16(h + 34, 16);
    memcpy(h + 36, "data", 4); put32(h + 40, bytes);
    file->fd = open(file->temporary, O_CREAT | O_EXCL | O_WRONLY, 0666);
    if (file->fd < 0) return ESP_FAIL;
    if (!stream_file_write(file->fd, h, 44)) {close(file->fd); file->fd = -1; return ESP_FAIL;}
    return ESP_OK;
}

bool stream_file_verify(stream_file_t *file, uint32_t bytes, uint32_t crc, void *scratch, size_t capacity)
{
    int fd = open(file->temporary, O_RDONLY);
    if (fd < 0) return false;
    struct stat st;
    uint8_t header[44];
    bool valid = fstat(fd, &st) == 0 && st.st_size == (off_t)(bytes + 44) &&
        read(fd, header, 44) == 44 && !memcmp(header, file->header, 44);
    uint32_t actual = 0, offset = 0;
    while (valid && offset < bytes) {
        size_t wanted = bytes - offset;
        if (wanted > capacity) wanted = capacity;
        ssize_t n = read(fd, scratch, wanted);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) {valid = false; break;}
        actual = capture_crc32_update(actual, scratch, n);
        offset += n;
        if (offset % (256U * 1024U) == 0) vTaskDelay(1);
    }
    if (close(fd)) valid = false;
    return valid && offset == bytes && actual == crc;
}

bool stream_file_publish(stream_file_t *file, const char *metadata)
{
    char path[80];
    snprintf(path, sizeof path, "%s/INFO.TXT", file->directory);
    int fd = open(path, O_WRONLY | O_CREAT | O_EXCL, 0666);
    if (fd < 0) return false;
    bool valid = stream_file_write(fd, metadata, strlen(metadata)) && fsync(fd) == 0;
    if (close(fd)) valid = false;
    if (!valid) {unlink(path); return false;}
    if (rename(file->temporary, file->final)) {unlink(path); return false;}
    return true;
}
