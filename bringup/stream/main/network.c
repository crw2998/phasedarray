#include "network.h"
#include <stdio.h>
#include <limits.h>
#include <stdlib.h>
#include <stdatomic.h>
#include <string.h>
#include <time.h>
#include "cJSON.h"
#include "esp_crt_bundle.h"
#include "esp_event.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_netif_sntp.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/task.h"
#include "nvs_flash.h"

/* Defaults do not replace values in an existing generated sdkconfig. Reject
 * that stale allocation at compile time, keeping CMake regeneration usable. */
#if CONFIG_ESP_SYSTEM_EVENT_TASK_STACK_SIZE < 8192
#error "stream_bringup requires event stack >= 8192; run: idf.py set-target esp32s3"
#endif
#if CONFIG_LWIP_TCP_SND_BUF_DEFAULT < 64800 || CONFIG_MBEDTLS_SSL_OUT_CONTENT_LEN < 16384
#error "stream_bringup requires larger TCP/TLS buffers; run: idf.py set-target esp32s3"
#endif
#if !CONFIG_SPIRAM_TRY_ALLOCATE_WIFI_LWIP || !CONFIG_ESP_WIFI_STATIC_TX_BUFFER || CONFIG_ESP_WIFI_STATIC_TX_BUFFER_NUM < 32
#error "stream_bringup requires PSRAM-backed network allocation and 32 static TX buffers; run: idf.py set-target esp32s3"
#endif

#define WIFI_CONNECTED BIT0
#define WIFI_FAILED BIT1
static EventGroupHandle_t wifi_events;
static bool wifi_initialized;
static _Atomic bool wifi_active;
static _Atomic unsigned wifi_retries;
static _Atomic unsigned event_stack_min_free = UINT_MAX;

static void observe_event_stack(void)
{
    /* The pinned Xtensa port uses byte-sized StackType_t. Keep all reporting
     * out of the event callback so the observation itself stays lightweight. */
    unsigned free_bytes = uxTaskGetStackHighWaterMark(NULL) * sizeof(StackType_t);
    if (free_bytes < atomic_load(&event_stack_min_free)) atomic_store(&event_stack_min_free, free_bytes);
}

unsigned stream_wifi_event_stack_free(void)
{
    unsigned free_bytes = atomic_load(&event_stack_min_free);
    return free_bytes == UINT_MAX ? 0 : free_bytes;
}

static void wifi_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    (void)arg; (void)data;
    observe_event_stack();
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START && wifi_active) {
        esp_wifi_connect();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        xEventGroupClearBits(wifi_events, WIFI_CONNECTED);
        if (wifi_active && wifi_retries++ < 5) esp_wifi_connect();
        else xEventGroupSetBits(wifi_events, WIFI_FAILED);
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        wifi_retries = 0;
        xEventGroupSetBits(wifi_events, WIFI_CONNECTED);
    }
    observe_event_stack();
}

esp_err_t stream_wifi_connect(const stream_config_t *config)
{
    esp_err_t err;
    if (!wifi_initialized) {
        esp_log_level_set("wifi", ESP_LOG_WARN);
        esp_log_level_set("wifi_init", ESP_LOG_WARN);
        /* Fail rather than silently erase an existing NVS partition. */
        if ((err = nvs_flash_init()) != ESP_OK) return err;
        if ((err = esp_netif_init()) != ESP_OK) return err;
        if ((err = esp_event_loop_create_default()) != ESP_OK) return err;
        if (!esp_netif_create_default_wifi_sta()) return ESP_ERR_NO_MEM;
        wifi_events = xEventGroupCreate();
        if (!wifi_events) return ESP_ERR_NO_MEM;
        wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
        if ((err = esp_wifi_init(&init)) != ESP_OK) return err;
        if ((err = esp_wifi_set_storage(WIFI_STORAGE_RAM)) != ESP_OK) return err;
        if ((err = esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, wifi_event, NULL)) != ESP_OK) return err;
        if ((err = esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, wifi_event, NULL)) != ESP_OK) return err;
        wifi_initialized = true;
    }
    wifi_config_t wifi = {0};
    memcpy(wifi.sta.ssid, config->wifi_ssid, strlen(config->wifi_ssid));
    memcpy(wifi.sta.password, config->wifi_password, strlen(config->wifi_password));
    wifi.sta.threshold.authmode = config->wifi_password[0] ? WIFI_AUTH_WPA2_PSK : WIFI_AUTH_OPEN;
    wifi.sta.sae_pwe_h2e = WPA3_SAE_PWE_BOTH;
    if ((err = esp_wifi_set_mode(WIFI_MODE_STA)) != ESP_OK) return err;
    err = esp_wifi_set_config(WIFI_IF_STA, &wifi);
    memset(&wifi, 0, sizeof wifi);
    if (err != ESP_OK) return err;
    wifi_retries = 0;
    xEventGroupClearBits(wifi_events, WIFI_CONNECTED | WIFI_FAILED);
    wifi_active = true;
    if ((err = esp_wifi_start()) != ESP_OK) {wifi_active = false; return err;}
    esp_wifi_set_ps(WIFI_PS_NONE);
    puts("ARRAY NOTE connecting to 2.4 GHz Wi-Fi...");
    EventBits_t bits = xEventGroupWaitBits(wifi_events, WIFI_CONNECTED | WIFI_FAILED,
                                          pdFALSE, pdFALSE, pdMS_TO_TICKS(30000));
    if (!(bits & WIFI_CONNECTED)) return ESP_ERR_TIMEOUT;
    wifi_ap_record_t ap;
    if (esp_wifi_sta_get_ap_info(&ap) == ESP_OK) {
        printf("ARRAY NOTE Wi-Fi RSSI=%d dBm channel=%u\n", ap.rssi, ap.primary);
    }
    printf("ARRAY NOTE Wi-Fi connected; sys_evt minimum free stack=%u bytes; synchronizing time for certificate verification.\n",
           stream_wifi_event_stack_free());
    time_t current;
    time(&current);
    if (current < 1735689600) {
        esp_sntp_config_t sntp = ESP_NETIF_SNTP_DEFAULT_CONFIG("pool.ntp.org");
        if ((err = esp_netif_sntp_init(&sntp)) != ESP_OK) return err;
        err = esp_netif_sntp_sync_wait(pdMS_TO_TICKS(20000));
        esp_netif_sntp_deinit();
        if (err != ESP_OK) return err;
    }
    return ESP_OK;
}

void stream_wifi_stop(void)
{
    wifi_active = false;
    if (wifi_initialized) esp_wifi_stop();
}

static esp_http_client_handle_t make_client(const stream_config_t *config, const char *path)
{
    char url[512], authorization[160];
    int length = snprintf(url, sizeof url, "%s%s", config->upload_url, path);
    if (length < 0 || (size_t)length >= sizeof url) return NULL;
    esp_http_client_config_t http = {
        .url = url, .method = HTTP_METHOD_POST, .timeout_ms = 5000,
        .crt_bundle_attach = esp_crt_bundle_attach,
        .disable_auto_redirect = true, .buffer_size = 2048, .buffer_size_tx = 2048,
    };
    esp_http_client_handle_t client = esp_http_client_init(&http);
    if (!client) return NULL;
    snprintf(authorization, sizeof authorization, "Bearer %s", config->upload_password);
    esp_http_client_set_header(client, "Authorization", authorization);
    esp_http_client_set_header(client, "Connection", "close");
    memset(authorization, 0, sizeof authorization);
    return client;
}

esp_err_t stream_network_write(esp_http_client_handle_t client, const void *data, size_t length)
{
    const char *bytes = data;
    while (length) {
        int written = esp_http_client_write(client, bytes, length);
        if (written <= 0) return ESP_FAIL;
        bytes += written;
        length -= written;
    }
    return ESP_OK;
}

static cJSON *read_reply(esp_http_client_handle_t client, int wanted_status)
{
    if (esp_http_client_fetch_headers(client) < 0) return NULL;
    int status = esp_http_client_get_status_code(client);
    char reply[2048];
    int length = esp_http_client_read_response(client, reply, sizeof reply - 1);
    if (length < 0 || status != wanted_status) {
        printf("ARRAY NOTE receiver HTTP status=%d\n", status);
        return NULL;
    }
    reply[length] = 0;
    return cJSON_Parse(reply);
}

static cJSON *post_json(const stream_config_t *config, const char *path, cJSON *body, int status)
{
    char *text = cJSON_PrintUnformatted(body);
    if (!text) return NULL;
    esp_http_client_handle_t client = make_client(config, path);
    cJSON *reply = NULL;
    if (client) {
        esp_http_client_set_header(client, "Content-Type", "application/json");
        if (esp_http_client_open(client, strlen(text)) == ESP_OK &&
            stream_network_write(client, text, strlen(text)) == ESP_OK) reply = read_reply(client, status);
        esp_http_client_close(client);
        esp_http_client_cleanup(client);
    }
    free(text);
    return reply;
}

esp_err_t stream_network_begin(const stream_config_t *config, char id[33], esp_http_client_handle_t *upload)
{
    *upload = NULL;
    uint8_t mac[6];
    if (esp_wifi_get_mac(WIFI_IF_STA, mac) != ESP_OK) return ESP_FAIL;
    char device[32];
    snprintf(device, sizeof device, "esp32s3-%02x%02x%02x%02x%02x%02x",
             mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
    cJSON *body = cJSON_CreateObject();
    if (!body) return ESP_ERR_NO_MEM;
    cJSON_AddStringToObject(body, "device_id", device);
    cJSON_AddNumberToObject(body, "seconds", config->seconds);
    cJSON *reply = post_json(config, "/v1/captures", body, 201);
    cJSON_Delete(body);
    cJSON *value = cJSON_GetObjectItemCaseSensitive(reply, "id");
    bool valid = cJSON_IsString(value) && strlen(value->valuestring) == 32 &&
        strspn(value->valuestring, "0123456789abcdef") == 32;
    if (valid) strcpy(id, value->valuestring);
    cJSON_Delete(reply);
    if (!valid) return ESP_FAIL;
    char path[96];
    snprintf(path, sizeof path, "/v1/captures/%s/audio", id);
    *upload = make_client(config, path);
    if (!*upload) return ESP_ERR_NO_MEM;
    esp_http_client_set_header(*upload, "Content-Type", "application/octet-stream");
    esp_err_t err = esp_http_client_open(*upload, config->seconds * 48000U * 16U);
    if (err != ESP_OK) {
        esp_http_client_cleanup(*upload);
        *upload = NULL;
    } else {
        printf("ARRAY NOTE upload TCP send buffer=%u TLS record=%u bytes; internal free=%zu largest=%zu bytes\n",
               CONFIG_LWIP_TCP_SND_BUF_DEFAULT, CONFIG_MBEDTLS_SSL_OUT_CONTENT_LEN,
               heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
               heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT));
    }
    return err;
}

esp_err_t stream_network_end(esp_http_client_handle_t client, uint32_t expected_bytes, uint32_t *remote_crc)
{
    cJSON *reply = read_reply(client, 200);
    cJSON *bytes = cJSON_GetObjectItemCaseSensitive(reply, "bytes");
    cJSON *crc = cJSON_GetObjectItemCaseSensitive(reply, "crc32");
    bool valid = cJSON_IsNumber(bytes) && bytes->valuedouble == expected_bytes &&
        cJSON_IsNumber(crc) && crc->valuedouble >= 0 && crc->valuedouble <= UINT32_MAX &&
        crc->valuedouble == (uint32_t)crc->valuedouble;
    if (valid) *remote_crc = (uint32_t)crc->valuedouble;
    cJSON_Delete(reply);
    esp_http_client_close(client);
    esp_http_client_cleanup(client);
    return valid ? ESP_OK : ESP_FAIL;
}

bool stream_network_finish(const stream_config_t *config, const char *id, uint32_t frames,
                           uint32_t crc, bool capture_ok, bool sd_ok, const char *metrics)
{
    cJSON *body = cJSON_CreateObject(), *measurement = cJSON_Parse(metrics);
    if (!body || !measurement) {cJSON_Delete(body); cJSON_Delete(measurement); return false;}
    cJSON_AddNumberToObject(body, "frames", frames);
    cJSON_AddNumberToObject(body, "crc32", crc);
    cJSON_AddBoolToObject(body, "capture_ok", capture_ok);
    cJSON_AddBoolToObject(body, "sd_ok", sd_ok);
    cJSON_AddItemToObject(body, "metrics", measurement);
    char path[96];
    snprintf(path, sizeof path, "/v1/captures/%s/finish", id);
    cJSON *reply = post_json(config, path, body, 200);
    bool verified = cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(reply, "verified"));
    cJSON_Delete(reply);
    cJSON_Delete(body);
    return verified;
}
