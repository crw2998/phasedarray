idf_component_register(SRCS "main.c" INCLUDE_DIRS "."
    REQUIRES esp_driver_gpio esp_driver_i2c esp_adc esp_psram esp_timer heap)
