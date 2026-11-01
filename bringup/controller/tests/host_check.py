#!/usr/bin/env python3
"""Compile the real diagnostics against mocks; verify power stays off on failures.

This is not an ESP target build or validation of the real IDF ABI.
Run: uv run --no-project --python 3.12 bringup/controller/tests/host_check.py
"""
from pathlib import Path
import subprocess
import tempfile

SOURCE = Path(__file__).resolve().parents[1] / "main/main.c"
HEADERS = [
    "driver/gpio.h", "driver/i2c_master.h", "esp_adc/adc_cali.h",
    "esp_adc/adc_cali_scheme.h", "esp_adc/adc_oneshot.h", "esp_err.h",
    "esp_heap_caps.h", "esp_psram.h", "freertos/FreeRTOS.h", "freertos/task.h",
]
MOCK = r'''
#include <assert.h>
#include <setjmp.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
typedef int esp_err_t;
#define ESP_OK 0
#define ESP_ERROR_CHECK(x) assert((x) == ESP_OK)
static const char *esp_err_to_name(int e) { return e ? "mock failure" : "ESP_OK"; }
enum {GPIO_NUM_1=1, GPIO_NUM_2=2, GPIO_NUM_12=12, GPIO_NUM_21=21, GPIO_NUM_47=47,
      GPIO_MODE_INPUT=1, GPIO_MODE_OUTPUT=2, ADC_CHANNEL_8=8, ADC_UNIT_1=1,
      ADC_ATTEN_DB_12=12, ADC_BITWIDTH_DEFAULT=0, MALLOC_CAP_SPIRAM=1,
      MALLOC_CAP_8BIT=2, I2C_NUM_0=0, I2C_ADDR_BIT_LEN_7=7, I2C_CLK_SRC_DEFAULT=0};
typedef struct {uint64_t pin_bit_mask; int mode;} gpio_config_t;
typedef struct {int unit_id;} adc_oneshot_unit_init_cfg_t;
typedef struct {int atten,bitwidth;} adc_oneshot_chan_cfg_t;
typedef struct {int unit_id,chan,atten,bitwidth;} adc_cali_curve_fitting_config_t;
typedef struct {int dev_addr_length,device_address,scl_speed_hz;} i2c_device_config_t;
typedef struct {int i2c_port,sda_io_num,scl_io_num,clk_source,glitch_ignore_cnt;
 struct {bool enable_internal_pullup;} flags;} i2c_master_bus_config_t;
typedef void *adc_oneshot_unit_handle_t;
typedef void *adc_cali_handle_t;
typedef void *i2c_master_bus_handle_t;
typedef void *i2c_master_dev_handle_t;
static int scenario, levels[64], configured, reads, transactions;
static jmp_buf completed;
static int gpio_set_level(int pin,int level) {
 assert((pin==21 && level==0)||(pin==12 && level==1));
 levels[pin]=level; return ESP_OK;
}
static int gpio_config(const gpio_config_t *c) {
 assert(levels[21]==0 && levels[12]==1);
 if(c->mode==GPIO_MODE_OUTPUT) assert(c->pin_bit_mask==((1ULL<<21)|(1ULL<<12)));
 else assert(c->mode==GPIO_MODE_INPUT && c->pin_bit_mask==(1ULL<<47));
 configured++; return ESP_OK;
}
static int gpio_get_level(int p) {assert(p==47);return 1;}
static bool esp_psram_is_initialized(void) {return scenario!=1;}
static size_t esp_psram_get_size(void) {return 8388608;}
static void *heap_caps_malloc(size_t n,int caps) {
 assert(caps==(MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));
 return scenario==5 ? NULL : malloc(n);
}
static void heap_caps_free(void *p) {free(p);}
static int adc_oneshot_new_unit(const adc_oneshot_unit_init_cfg_t *c,void **h) {
 assert(c->unit_id==ADC_UNIT_1);*h=(void *)1;return 0;
}
static int adc_oneshot_config_channel(void *h,int ch,const adc_oneshot_chan_cfg_t *c) {
 assert(h && ch==8 && c->atten==12);return 0;
}
static int adc_cali_create_scheme_curve_fitting(const adc_cali_curve_fitting_config_t *c,void **h) {
 assert(c->unit_id==1 && c->chan==8 && c->atten==12);
 if(scenario==2)return -1;
 *h=(void *)2;return 0;
}
static int adc_oneshot_read(void *h,int ch,int *raw) {
 assert(h && ch==8);reads++;*raw=600;return scenario==4 ? -1 : 0;
}
static int adc_cali_raw_to_voltage(void *h,int raw,int *mv) {
 assert(h && raw==600);*mv=460;return 0;
}
static int i2c_new_master_bus(const i2c_master_bus_config_t *c,void **h) {
 assert(c->sda_io_num==1 && c->scl_io_num==2);
 *h=(void *)3;return 0;
}
static int i2c_master_bus_add_device(void *h,const i2c_device_config_t *c,void **d) {
 assert(h && c->device_address==0x77 && c->scl_speed_hz==100000);
 *d=(void *)4;return 0;
}
static int i2c_master_transmit_receive(void *d,const uint8_t *tx,size_t nt,
 uint8_t *rx,size_t nr,int timeout) {
 assert(d && nt==1 && *tx==0 && nr==1 && timeout==100);
 transactions++;*rx=scenario==6 ? 0x60 : 0x50;return scenario==3 ? -1 : 0;
}
static int i2c_master_bus_rm_device(void *d) {assert(d);return 0;}
#define pdMS_TO_TICKS(x) (x)
static void vTaskDelay(int ticks) {
 if(ticks==5000) {
   assert(configured==2 && levels[21]==0 && levels[12]==1);
   assert(reads==(scenario==4 ? 1 : 64) && transactions==1);
   longjmp(completed,1);
 }
}
void app_main(void);
int main(int argc,char **argv) {
 assert(argc==2);scenario=atoi(argv[1]);levels[21]=-1;levels[12]=-1;
 if(!setjmp(completed)) app_main();
 return 0;
}
'''

with tempfile.TemporaryDirectory(prefix="array-stage1-") as name:
    root = Path(name)
    for header in HEADERS:
        path = root / header
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    (root / "mock.h").write_text(MOCK)
    binary = root / "check"
    subprocess.run([
        "cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(root),
        "-include", str(root / "mock.h"), str(SOURCE), "-o", str(binary),
    ], check=True)
    expected = [
        "PSRAM 1 MiB pattern test: PASS.", "PSRAM FAIL: initialization failed",
        "CC calibration unavailable", "Pressure sensor 0x77 read FAIL",
        "CC read FAIL", "PSRAM FAIL: could not allocate",
        "UNEXPECTED (BMP388 should report 0x50)",
    ]
    for scenario, message in enumerate(expected):
        result = subprocess.run([str(binary), str(scenario)], check=True,
                                capture_output=True, text=True)
        assert message in result.stdout, result.stdout
        if scenario == 2:
            assert "calibrated=" not in result.stdout
    print("PASS: seven nominal/failure scenarios; real C source compiled with mocks;")
    print("power and clocks remain disabled, ADC and sensor accesses use board pins.")
