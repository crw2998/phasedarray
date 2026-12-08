#include "config.h"
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include "cJSON.h"

static bool field(cJSON *json, const char *name, char *destination, size_t capacity, bool empty)
{
    cJSON *value = cJSON_GetObjectItemCaseSensitive(json, name);
    if (!cJSON_IsString(value) || (!empty && !value->valuestring[0]) ||
        strlen(value->valuestring) >= capacity || strchr(value->valuestring, '\r') ||
        strchr(value->valuestring, '\n')) return false;
    strcpy(destination, value->valuestring);
    return true;
}

esp_err_t stream_read_config(stream_config_t *config)
{
    memset(config, 0, sizeof *config);
    FILE *file = fopen("/sdcard/CONFIG.TXT", "rb");
    if (!file) {
        puts("ARRAY ERROR config_missing; put Wi-Fi and receiver settings in SD root CONFIG.TXT");
        return ESP_ERR_NOT_FOUND;
    }
    char text[2049];
    size_t size = fread(text, 1, sizeof text - 1, file);
    bool too_long = fgetc(file) != EOF;
    bool bad = ferror(file);
    if (fclose(file)) bad = true;
    text[size] = '\0';
    if (too_long || bad || memchr(text, 0, size)) return ESP_ERR_INVALID_SIZE;
    cJSON *json = cJSON_ParseWithLengthOpts(text, size + 1, NULL, true);
    memset(text, 0, sizeof text);
    if (!cJSON_IsObject(json)) {cJSON_Delete(json); return ESP_ERR_INVALID_ARG;}
    bool valid = field(json, "wifi_ssid", config->wifi_ssid, sizeof config->wifi_ssid, false) &&
        field(json, "wifi_password", config->wifi_password, sizeof config->wifi_password, true) &&
        field(json, "upload_url", config->upload_url, sizeof config->upload_url, false) &&
        field(json, "upload_password", config->upload_password, sizeof config->upload_password, false);
    cJSON *seconds = cJSON_GetObjectItemCaseSensitive(json, "seconds");
    valid = valid && cJSON_IsNumber(seconds) && seconds->valuedouble >= 1 && seconds->valuedouble <= 300 &&
        seconds->valuedouble == seconds->valueint;
    if (valid) config->seconds = seconds->valueint;
    valid = valid && !strncmp(config->upload_url, "https://", 8) && strlen(config->upload_url) > 8 &&
        strlen(config->upload_password) >= 24 && !strchr(config->upload_url, '?') &&
        !strchr(config->upload_url, '#') && !strchr(config->upload_url, '@') &&
        !strchr(config->upload_url, ' ');
    size_t wifi_length = strlen(config->wifi_password);
    valid = valid && (wifi_length == 0 || (wifi_length >= 8 && wifi_length <= 63) ||
        (wifi_length == 64 && strspn(config->wifi_password, "0123456789abcdefABCDEF") == 64));
    size_t length = strlen(config->upload_url);
    if (length && config->upload_url[length - 1] == '/') config->upload_url[length - 1] = 0;
    cJSON_Delete(json);
    if (!valid) {
        memset(config, 0, sizeof *config);
        puts("ARRAY ERROR invalid_CONFIG.TXT; check field names, HTTPS URL and seconds=1..300");
        return ESP_ERR_INVALID_ARG;
    }
    puts("ARRAY NOTE CONFIG.TXT loaded; credentials are not printed or stored in NVS.");
    return ESP_OK;
}
