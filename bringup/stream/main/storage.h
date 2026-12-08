#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"

typedef struct {
    char directory[64], temporary[80], final[80];
    uint8_t header[44];
    int fd;
} stream_file_t;

esp_err_t stream_mount(void);
esp_err_t stream_unmount(void);
esp_err_t stream_file_begin(stream_file_t *file, uint32_t bytes);
bool stream_file_write(int fd, const void *data, size_t bytes);
bool stream_file_verify(stream_file_t *file, uint32_t bytes, uint32_t crc, void *scratch, size_t capacity);
bool stream_file_publish(stream_file_t *file, const char *metadata);
