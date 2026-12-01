//! Board control pins and the USB-supply interlock, ported from
//! `bringup/capture/main/main.c` (same pins, same ADC calibration scheme,
//! same 380..1000 mV CC bench window). Mic power (GPIO21) and the clock
//! buffer enable (GPIO12) are otherwise driven only by native_pdm.c, which
//! refuses to start unless the caller passes `usb_supply_qualified`.

use esp_idf_svc::sys::*;
use std::sync::Arc;

pub const BOOT: gpio_num_t = gpio_num_t_GPIO_NUM_0;
pub const MIC_POWER: gpio_num_t = gpio_num_t_GPIO_NUM_21;
pub const CLOCK_DISABLE: gpio_num_t = gpio_num_t_GPIO_NUM_12;
pub const FAULT: gpio_num_t = gpio_num_t_GPIO_NUM_47;
const CC_CHANNEL: adc_channel_t = adc_channel_t_ADC_CHANNEL_8; // GPIO9
/// Bench interlock used with the stage-1 source (~440 mV both orientations).
/// Not a complete USB-C current policy; it can reject valid sources.
pub const CC_MIN_MV: i32 = 380;
pub const CC_MAX_MV: i32 = 1000;

/// Mic power off, clocks disabled (latches preloaded before enabling outputs).
pub fn safe_init() {
    unsafe {
        gpio_set_level(CLOCK_DISABLE, 1);
        gpio_set_level(MIC_POWER, 0);
        let out = gpio_config_t {
            pin_bit_mask: (1u64 << CLOCK_DISABLE) | (1u64 << MIC_POWER),
            mode: gpio_mode_t_GPIO_MODE_OUTPUT,
            ..Default::default()
        };
        gpio_config(&out);
        let inp = gpio_config_t { pin_bit_mask: (1u64 << BOOT) | (1u64 << FAULT), mode: gpio_mode_t_GPIO_MODE_INPUT, ..Default::default() };
        gpio_config(&inp);
    }
}

pub fn boot_pressed() -> bool {
    unsafe { gpio_get_level(BOOT) == 0 }
}

pub fn fault_ok() -> bool {
    unsafe { gpio_get_level(FAULT) != 0 }
}

struct AdcInner {
    unit: adc_oneshot_unit_handle_t,
    cali: adc_cali_handle_t,
}
// The handles are used under the mutex only.
unsafe impl Send for AdcInner {}

#[derive(Clone)]
pub struct Adc(Arc<std::sync::Mutex<AdcInner>>);

impl Adc {
    pub fn new() -> Self {
        let mut unit: adc_oneshot_unit_handle_t = std::ptr::null_mut();
        let mut cali: adc_cali_handle_t = std::ptr::null_mut();
        unsafe {
            let ucfg = adc_oneshot_unit_init_cfg_t { unit_id: adc_unit_t_ADC_UNIT_1, ..Default::default() };
            if adc_oneshot_new_unit(&ucfg, &mut unit) == ESP_OK {
                let ccfg = adc_oneshot_chan_cfg_t { atten: adc_atten_t_ADC_ATTEN_DB_12, bitwidth: adc_bitwidth_t_ADC_BITWIDTH_DEFAULT };
                adc_oneshot_config_channel(unit, CC_CHANNEL, &ccfg);
                let k = adc_cali_curve_fitting_config_t {
                    unit_id: adc_unit_t_ADC_UNIT_1,
                    chan: CC_CHANNEL,
                    atten: adc_atten_t_ADC_ATTEN_DB_12,
                    bitwidth: adc_bitwidth_t_ADC_BITWIDTH_DEFAULT,
                };
                if adc_cali_create_scheme_curve_fitting(&k, &mut cali) != ESP_OK {
                    cali = std::ptr::null_mut();
                }
            } else {
                unit = std::ptr::null_mut();
            }
        }
        Self(Arc::new(std::sync::Mutex::new(AdcInner { unit, cali })))
    }

    pub fn calibrated(&self) -> bool {
        let a = self.0.lock().unwrap();
        !a.unit.is_null() && !a.cali.is_null()
    }

    /// Every one of `samples` calibrated CC readings must lie in the bench
    /// window (as `source_allows_capture` in the C bring-up). Returns the range.
    pub fn cc_range_mv(&self, samples: usize) -> Result<(i32, i32), String> {
        let a = self.0.lock().unwrap();
        if a.unit.is_null() || a.cali.is_null() {
            return Err("CC ADC calibration unavailable".into());
        }
        let (mut lo, mut hi) = (i32::MAX, i32::MIN);
        for _ in 0..samples {
            let (mut raw, mut mv) = (0i32, 0i32);
            unsafe {
                if adc_oneshot_read(a.unit, CC_CHANNEL, &mut raw) != ESP_OK || adc_cali_raw_to_voltage(a.cali, raw, &mut mv) != ESP_OK {
                    return Err("CC ADC read failed".into());
                }
            }
            lo = lo.min(mv);
            hi = hi.max(mv);
            std::thread::sleep(std::time::Duration::from_millis(1));
        }
        Ok((lo, hi))
    }

    pub fn cc_window_ok(&self, samples: usize) -> Result<bool, String> {
        let (lo, hi) = self.cc_range_mv(samples)?;
        Ok(lo >= CC_MIN_MV && hi <= CC_MAX_MV)
    }
}
