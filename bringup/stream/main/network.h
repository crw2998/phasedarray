#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "config.h"
#include "esp_err.h"
#include "esp_http_client.h"

esp_err_t stream_wifi_connect(const stream_config_t *config);
void stream_wifi_stop(void);
/* Smallest observed free stack in sys_evt callbacks, in ESP-IDF bytes. */
unsigned stream_wifi_event_stack_free(void);
esp_err_t stream_network_begin(const stream_config_t *config, char id[33], esp_http_client_handle_t *upload);
esp_err_t stream_network_write(esp_http_client_handle_t client, const void *data, size_t length);
/* Consumes and cleans up client, on both success and failure. */
esp_err_t stream_network_end(esp_http_client_handle_t client, uint32_t expected_bytes, uint32_t *remote_crc);
bool stream_network_finish(const stream_config_t *config, const char *id, uint32_t frames,
                           uint32_t crc, bool capture_ok, bool sd_ok, const char *metrics);
