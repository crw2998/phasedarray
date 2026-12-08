#pragma once
#include "esp_err.h"

typedef struct {
    char wifi_ssid[33], wifi_password[65], upload_url[384], upload_password[129];
    unsigned seconds;
} stream_config_t;

/* /sdcard/CONFIG.TXT is deliberately never echoed to logs or saved in NVS. */
esp_err_t stream_read_config(stream_config_t *config);
