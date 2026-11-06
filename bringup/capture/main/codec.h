#pragma once
#include <stddef.h>
#include <stdint.h>
uint32_t capture_crc32(const void *data, size_t length);
/* Extend a finalized CRC; use 0 for the first chunk. */
uint32_t capture_crc32_update(uint32_t previous, const void *data, size_t length);
/* out must provide 4 * ((length + 2) / 3) + 1 bytes. */
void capture_base64(const uint8_t *data, size_t length, char *out);
