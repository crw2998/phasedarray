#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"
#define NATIVE_PDM_ERR_DROPPED_FRAME ((esp_err_t)0x7101)
/* ESP-IDF v5.5.1, target esp32s3. Port order:1A,1B,2A,2B,3A,3B,4A,4B.
 * dma_index_by_port must be the calibrated 0..7 permutation from single-port tests.
 * usb_supply_qualified must reflect the board's CC/current policy, not a constant bypass.
 */
esp_err_t native_pdm_start(uint8_t connected_ports, const uint8_t dma_index_by_port[8], bool usb_supply_qualified);
/* out contains frames of popcount(connected_ports) signed16-bit samples in port order.
 * Capacity is in samples, not bytes; returns only complete frames.
 * NATIVE_PDM_ERR_DROPPED_FRAME stops acquisition and returns zero frames;
 * reject the current recording and restart explicitly. */
esp_err_t native_pdm_read(int16_t *out, size_t capacity_samples, size_t *frames);
esp_err_t native_pdm_stop(void);
