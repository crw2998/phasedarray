#pragma once
#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"

esp_err_t sd_save_mount(void);
esp_err_t sd_save_recording(const int16_t *pcm, size_t frames, uint32_t capture_id,
                           uint32_t crc, int64_t elapsed_us, char folder[9]);
esp_err_t sd_save_unmount(void);
