idf_component_register(
    SRCS "main.c" "codec.c" "../../../firmware/native_pdm.c"
    INCLUDE_DIRS "." "../../../firmware"
    REQUIRES esp_driver_gpio esp_driver_i2s esp_adc esp_psram esp_timer heap)
