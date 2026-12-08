idf_component_register(
    SRCS "../../capture/main/main.c" "../../capture/main/codec.c"
         "../../../firmware/native_pdm.c" "sd_save.c" "wav_store.c"
    INCLUDE_DIRS "." "../../capture/main" "../../../firmware"
    REQUIRES esp_driver_gpio esp_driver_i2s esp_adc esp_psram esp_timer heap
             fatfs sdmmc esp_driver_sdmmc)
target_compile_definitions(${COMPONENT_LIB} PRIVATE ARRAY_CAPTURE_SD=1)
