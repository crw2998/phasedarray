idf_component_register(
    SRCS "main.c" "broadcast.c" "storage.c" "network.c" "config.c"
         "../../capture/main/codec.c" "../../../firmware/native_pdm.c"
    INCLUDE_DIRS "." "../../capture/main" "../../../firmware"
    REQUIRES esp_driver_gpio esp_driver_i2s esp_adc esp_psram esp_timer heap
             fatfs sdmmc esp_driver_sdmmc esp_wifi esp_event esp_netif nvs_flash
             esp_http_client mbedtls json)
