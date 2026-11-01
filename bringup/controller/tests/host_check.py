#!/usr/bin/env python3
"""Compile real diagnostics against mocks; check timed power-test interlocks.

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
    "esp_timer.h",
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
enum {GPIO_NUM_0=0, GPIO_NUM_1=1, GPIO_NUM_2=2, GPIO_NUM_12=12, GPIO_NUM_21=21, GPIO_NUM_47=47,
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
static int mock_mv=460, mock_fault=1, mock_boot=1, enable_count;
static bool allow_power;
static int64_t mock_now;
typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(p) ((void)(p))
#define portEXIT_CRITICAL(p) ((void)(p))
typedef void *esp_timer_handle_t;
typedef struct {void (*callback)(void *); const char *name; bool skip_unhandled_events;} esp_timer_create_args_t;
static void (*timer_callback)(void *);
static int64_t esp_timer_get_time(void) {return mock_now;}
static int esp_timer_create(const esp_timer_create_args_t *c,void **h) {
 timer_callback=c->callback;*h=(void *)5;return 0;
}
static int esp_timer_start_periodic(void *h,uint64_t period) {
 assert(h && period==50000);return 0;
}
static jmp_buf completed;
static int gpio_set_level(int pin,int level) {
 assert((pin==21 && (level==0 || allow_power))||(pin==12 && level==1));
 if(pin==21 && level==1)enable_count++;
 levels[pin]=level; return ESP_OK;
}
static int gpio_config(const gpio_config_t *c) {
 assert(levels[21]==0 && levels[12]==1);
 if(c->mode==GPIO_MODE_OUTPUT) assert(c->pin_bit_mask==((1ULL<<21)|(1ULL<<12)));
 else assert(c->mode==GPIO_MODE_INPUT && c->pin_bit_mask==((1ULL<<47)|1));
 configured++; return ESP_OK;
}
static int gpio_get_level(int p) {assert(p==47 || p==0);return p==47 ? mock_fault : mock_boot;}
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
 assert(h && raw==600);*mv=mock_mv;return 0;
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
 mock_now+=(int64_t)ticks*1000;
 if(ticks==50) {
   assert(configured==2 && levels[21]==0 && levels[12]==1);
   assert(reads==(scenario==4 ? 1 : 64) && transactions==1 && enable_count==0);
   longjmp(completed,1);
 }
}
'''
MAIN = r'''
int main(int argc,char **argv) {
 assert(argc==2);scenario=atoi(argv[1]);levels[21]=-1;levels[12]=-1;
 if(!setjmp(completed)) app_main();
 if(scenario==2) {
   start_power_test();assert(!power_is_on() && enable_count==0);
 }
 if(scenario>=7) {
   allow_power=true;
   if(scenario==9) {
     mock_mv=210;start_power_test();assert(!power_is_on() && enable_count==0);
   } else if(scenario==10) {
     mock_fault=0;start_power_test();assert(!power_is_on() && enable_count==0);
   } else {
     mock_boot=0;poll_boot_button();mock_now+=200000;mock_boot=1;poll_boot_button();
     assert(power_is_on() && levels[21]==1 && levels[12]==1 && enable_count==1);
     if(scenario==7) {
       mock_now+=60000000;timer_callback(NULL);
       assert(!power_is_on() && power_stop_reason==POWER_TIMED_OUT);
     } else if(scenario==8) {
       mock_fault=0;timer_callback(NULL);
       assert(!power_is_on() && power_stop_reason==POWER_FAULTED);
     } else if(scenario==11) {
       mock_boot=0;poll_boot_button();mock_now+=200000;mock_boot=1;poll_boot_button();
       assert(!power_is_on() && power_stop_reason==POWER_BUTTON_OFF);
     } else if(scenario==12) {
       mock_boot=0;poll_boot_button();mock_now+=60000000;timer_callback(NULL);
       assert(!power_is_on());mock_boot=1;poll_boot_button();
       assert(!power_is_on() && enable_count==1);
     } else if(scenario==13) {
       mock_mv=210;cc_reading_t reading=cc_report();
       if(!cc_allows_test(reading))stop_power_test(POWER_CC_LOST);
       assert(!power_is_on() && power_stop_reason==POWER_CC_LOST);
     }
     assert(levels[21]==0 && levels[12]==1);
   }
 }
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
    harness = root / "harness.c"
    harness.write_text('#include "mock.h"\n#include "' + str(SOURCE) + '"\n' + MAIN)
    binary = root / "check"
    subprocess.run([
        "cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(root),
        str(harness), "-o", str(binary),
    ], check=True)
    expected = [
        "PSRAM 1 MiB pattern test: PASS.", "PSRAM FAIL: initialization failed",
        "CC calibration unavailable", "Pressure sensor 0x77 read FAIL",
        "CC read FAIL", "PSRAM FAIL: could not allocate",
        "UNEXPECTED (BMP388 should report 0x50)",
    ]
    for scenario in range(14):
        result = subprocess.run([str(binary), str(scenario)], check=True,
                                capture_output=True, text=True)
        if scenario < 7:
            assert expected[scenario] in result.stdout, result.stdout
        if scenario == 2:
            assert "calibrated=" not in result.stdout
    print("PASS: 14 scenarios; nominal diagnostics, calibrated-CC gate, fault refusal,")
    print("power timeout, fault shutdown, BOOT stop, CC loss, and hold-across-timeout.")
    print("Clocks always disabled; power stays off until the explicit button request.")
