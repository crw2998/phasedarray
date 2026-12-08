//! Board control pins and the USB-supply interlock, ported from
//! `bringup/capture/main/main.c` (same pins, same ADC calibration scheme,
//! same 380..1000 mV CC bench window). Mic power (GPIO21) and the clock
//! buffer enable (GPIO12) are otherwise driven only by native_pdm.c, which
//! refuses to start unless the caller passes `usb_supply_qualified`.

use esp_idf_svc::sys::*;
use pacal_fw_logic::cc::{judge_capture, CcStats, Verdict};
use std::sync::Arc;

pub const BOOT: gpio_num_t = gpio_num_t_GPIO_NUM_0;
pub const MIC_POWER: gpio_num_t = gpio_num_t_GPIO_NUM_21;
pub const CLOCK_DISABLE: gpio_num_t = gpio_num_t_GPIO_NUM_12;
pub const FAULT: gpio_num_t = gpio_num_t_GPIO_NUM_47;
const CC_CHANNEL: adc_channel_t = adc_channel_t_ADC_CHANNEL_8; // GPIO9
// The CC sense window depends on the `supply` setting
// (pacal_fw_logic::console::Supply::cc_window_mv): usbc 380..1000 mV
// (the bench interlock used with the stage-1 source, ~440 mV both
// orientations), usb-default 150..1000 mV. Not a complete USB-C current
// policy; it can reject valid sources.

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

    /// `samples` calibrated CC readings (mV), 1 ms apart.
    pub fn cc_samples_mv(&self, samples: usize) -> Result<Vec<i32>, String> {
        let a = self.0.lock().unwrap();
        if a.unit.is_null() || a.cali.is_null() {
            return Err("CC ADC calibration unavailable".into());
        }
        let mut v = Vec::with_capacity(samples);
        for _ in 0..samples {
            let (mut raw, mut mv) = (0i32, 0i32);
            let name = |e: esp_err_t| unsafe { std::ffi::CStr::from_ptr(esp_err_to_name(e)) }.to_string_lossy().into_owned();
            let e = unsafe { adc_oneshot_read(a.unit, CC_CHANNEL, &mut raw) };
            if e != ESP_OK {
                return Err(format!("CC ADC read failed: adc_oneshot_read {}", name(e)));
            }
            let e = unsafe { adc_cali_raw_to_voltage(a.cali, raw, &mut mv) };
            if e != ESP_OK {
                return Err(format!("CC ADC read failed: adc_cali_raw_to_voltage {} (raw {raw})", name(e)));
            }
            v.push(mv);
            std::thread::sleep(std::time::Duration::from_millis(1));
        }
        Ok(v)
    }

    /// Min / median / max of `samples` readings. The pre-start gate requires
    /// every one in the window (`CcStats::all_in`, as `source_allows_capture`
    /// in the C bring-up).
    pub fn cc_stats_mv(&self, samples: usize) -> Result<CcStats, String> {
        let mut v = self.cc_samples_mv(samples)?;
        CcStats::of(&mut v).ok_or_else(|| "no CC samples".into())
    }

    /// The in-capture supply re-check: 16 samples, judged by their
    /// **median** against the window (pacal_fw_logic::cc): Wi-Fi TX bursts
    /// make single samples dip, a supply loss moves all of them. On a
    /// failure (median outside, or the ADC fails) re-sample up to 3 more
    /// times ~100 ms apart and report failure only if every attempt fails.
    /// Failed attempts are logged with min/median/max or the ADC error;
    /// outlier samples of a passing attempt are only counted.
    /// Returns (ok, the last attempt's stats, outlier samples).
    pub fn cc_capture_check(&self, window: (i32, i32)) -> (bool, Result<CcStats, String>, u32) {
        let (min_mv, max_mv) = window;
        let mut last = Err(String::new());
        for attempt in 1..=4 {
            match self.cc_samples_mv(16) {
                Ok(mut v) => {
                    let (st, verdict) = judge_capture(&mut v, window);
                    last = st.ok_or_else(|| "no CC samples".to_string());
                    match (verdict, st) {
                        (Verdict::Pass { outliers }, Some(st)) => {
                            if attempt > 1 {
                                log_info!("CC re-check {attempt}/4 passed: median {} mV (min {}, max {}); capture continues", st.med_mv, st.min_mv, st.max_mv);
                            }
                            return (true, last, outliers);
                        }
                        (_, Some(st)) => log_warn!(
                            "in-capture CC check {attempt}/4: median {} mV outside the {min_mv}..{max_mv} mV window (min {}, max {})",
                            st.med_mv,
                            st.min_mv,
                            st.max_mv
                        ),
                        (_, None) => log_warn!("in-capture CC check {attempt}/4: no samples"),
                    }
                }
                Err(e) => {
                    log_warn!("in-capture CC check {attempt}/4: {e}");
                    last = Err(e);
                }
            }
            if attempt < 4 {
                std::thread::sleep(std::time::Duration::from_millis(100));
            }
        }
        (false, last, 0)
    }
}
