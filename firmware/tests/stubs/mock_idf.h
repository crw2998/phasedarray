#ifndef MOCK_IDF_H
#define MOCK_IDF_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
typedef int esp_err_t;
#define ESP_OK 0
#define ESP_FAIL -1
#define ESP_ERR_INVALID_ARG 0x102
#define ESP_ERR_INVALID_STATE 0x103
#define ESP_ERR_TIMEOUT 0x107
#define DRAM_ATTR
#define IRAM_ATTR
#define CONFIG_IDF_TARGET_ESP32S3 1
#define GPIO_NUM_5 5
#define GPIO_NUM_6 6
#define GPIO_NUM_7 7
#define GPIO_NUM_10 10
#define GPIO_NUM_12 12
#define GPIO_NUM_15 15
#define GPIO_NUM_21 21
#define GPIO_NUM_47 47
#define GPIO_MODE_INPUT 1
#define GPIO_MODE_OUTPUT 2
#define GPIO_DRIVE_CAP_3 3
#define I2S_NUM_0 0
#define I2S_ROLE_MASTER 0
#define I2S_DATA_BIT_WIDTH_16BIT 16
#define I2S_SLOT_MODE_STEREO 2
#define I2S_PDM_DSR_8S 0
#define I2S_PDM_LINE_SLOT_ALL 255
#define pdMS_TO_TICKS(x) (x)
typedef void *i2s_chan_handle_t;
typedef struct { size_t size; } i2s_event_data_t;
typedef bool (*i2s_isr_callback_t)(i2s_chan_handle_t, i2s_event_data_t *, void *);
typedef struct { i2s_isr_callback_t on_recv_q_ovf; } i2s_event_callbacks_t;
typedef struct { uint64_t pin_bit_mask; int mode; } gpio_config_t;
typedef struct { int id,role,dma_desc_num,dma_frame_num; } i2s_chan_config_t;
typedef struct { int sample_rate_hz,bclk_div,dn_sample_mode; } mock_clk_t;
typedef struct { int data_bit_width,slot_mode,slot_mask; } mock_slot_t;
typedef struct { int clk,dins[4]; struct { bool clk_inv; } invert_flags; } mock_gpio_t;
typedef struct { mock_clk_t clk_cfg; mock_slot_t slot_cfg; mock_gpio_t gpio_cfg; } i2s_pdm_rx_config_t;
#define I2S_CHANNEL_DEFAULT_CONFIG(id_,role_) {.id=id_,.role=role_}
#define I2S_PDM_RX_CLK_DEFAULT_CONFIG(rate_) {.sample_rate_hz=rate_}
#define I2S_PDM_RX_SLOT_PCM_FMT_DEFAULT_CONFIG(bits_,mode_) {.data_bit_width=bits_,.slot_mode=mode_}
esp_err_t gpio_set_level(int,int);
esp_err_t gpio_config(const gpio_config_t *);
esp_err_t gpio_set_drive_capability(int,int);
int gpio_get_level(int);
void vTaskDelay(int);
esp_err_t i2s_new_channel(const i2s_chan_config_t *,void *,i2s_chan_handle_t *);
esp_err_t i2s_channel_init_pdm_rx_mode(i2s_chan_handle_t,const i2s_pdm_rx_config_t *);
esp_err_t i2s_channel_register_event_callback(i2s_chan_handle_t,const i2s_event_callbacks_t *,void *);
esp_err_t i2s_channel_enable(i2s_chan_handle_t);
esp_err_t i2s_channel_disable(i2s_chan_handle_t);
esp_err_t i2s_del_channel(i2s_chan_handle_t);
esp_err_t i2s_channel_read(i2s_chan_handle_t,void *,size_t,size_t *,uint32_t);
#endif
