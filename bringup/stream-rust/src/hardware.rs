//! Board wiring and native eight-slot PDM capture, using the ESP-IDF 5.5.1 ABI.
//! All application-level ownership and cleanup are implemented in Rust.

use anyhow::{bail, ensure, Context, Result};
use esp_idf_svc::sys;
use std::ffi::c_void;
use std::ptr;
use std::sync::atomic::{AtomicBool, Ordering};
use std::thread;
use std::time::Duration;

const MIC_POWER: i32 = 21;
const CLOCK_DISABLE: i32 = 12;
const FAULT: i32 = 47;
const BOOT: i32 = 0;
const FRAME_BYTES: usize = 16;
const READ_BYTES: usize = 2048;

// These globals must remain in internal SRAM: the I2S callback also runs when
// external flash/PSRAM caches are unavailable. It only stores one atomic byte.
#[link_section = ".dram1.bss"]
static RX_OVERFLOW: AtomicBool = AtomicBool::new(false);
static CAPTURE_ACTIVE: AtomicBool = AtomicBool::new(false);

fn check(code: sys::esp_err_t, operation: &'static str) -> Result<()> {
    if code == sys::ESP_OK {
        Ok(())
    } else {
        Err(anyhow::anyhow!("{operation}: ESP-IDF error {code}"))
    }
}

/// Set safe output latches before enabling either output driver.
pub fn init_controls() -> Result<()> {
    unsafe {
        check(sys::gpio_set_level(CLOCK_DISABLE, 1), "clock disable latch")?;
        check(sys::gpio_set_level(MIC_POWER, 0), "microphone power latch")?;
        let outputs = sys::gpio_config_t {
            pin_bit_mask: (1_u64 << CLOCK_DISABLE) | (1_u64 << MIC_POWER),
            mode: sys::gpio_mode_t_GPIO_MODE_OUTPUT,
            ..Default::default()
        };
        check(sys::gpio_config(&outputs), "microphone controls")?;
        let inputs = sys::gpio_config_t {
            pin_bit_mask: (1_u64 << BOOT) | (1_u64 << FAULT),
            mode: sys::gpio_mode_t_GPIO_MODE_INPUT,
            ..Default::default()
        };
        check(sys::gpio_config(&inputs), "BOOT/fault inputs")?;
    }
    Ok(())
}

/// Best-effort emergency shutdown. Always tries both independent controls.
pub fn power_off() {
    unsafe {
        sys::gpio_set_level(CLOCK_DISABLE, 1);
        sys::gpio_set_level(MIC_POWER, 0);
    }
}

pub fn boot_pressed() -> bool {
    unsafe { sys::gpio_get_level(BOOT) == 0 }
}

pub fn fault_high() -> bool {
    unsafe { sys::gpio_get_level(FAULT) != 0 }
}

/// Calibrated CC voltage and the board's active-low fault qualification.
pub struct SourceGate {
    adc: sys::adc_oneshot_unit_handle_t,
    calibration: sys::adc_cali_handle_t,
}

impl SourceGate {
    pub fn new() -> Result<Self> {
        let mut gate = Self {
            adc: ptr::null_mut(),
            calibration: ptr::null_mut(),
        };
        let unit = sys::adc_oneshot_unit_init_cfg_t {
            unit_id: sys::adc_unit_t_ADC_UNIT_1,
            ..Default::default()
        };
        unsafe {
            check(
                sys::adc_oneshot_new_unit(&unit, &mut gate.adc),
                "CC ADC unit",
            )?;
            let channel = sys::adc_oneshot_chan_cfg_t {
                atten: sys::adc_atten_t_ADC_ATTEN_DB_12,
                bitwidth: sys::adc_bitwidth_t_ADC_BITWIDTH_DEFAULT,
            };
            check(
                sys::adc_oneshot_config_channel(
                    gate.adc,
                    sys::adc_channel_t_ADC_CHANNEL_8,
                    &channel,
                ),
                "CC ADC channel",
            )?;
            let calibration = sys::adc_cali_curve_fitting_config_t {
                unit_id: sys::adc_unit_t_ADC_UNIT_1,
                chan: sys::adc_channel_t_ADC_CHANNEL_8,
                atten: channel.atten,
                bitwidth: channel.bitwidth,
            };
            check(
                sys::adc_cali_create_scheme_curve_fitting(&calibration, &mut gate.calibration),
                "CC ADC calibration",
            )?;
        }
        Ok(gate)
    }

    pub fn qualified(&mut self) -> Result<bool> {
        let (mut low, mut high) = (i32::MAX, i32::MIN);
        for _ in 0..64 {
            let (mut raw, mut mv) = (0, 0);
            unsafe {
                check(
                    sys::adc_oneshot_read(self.adc, sys::adc_channel_t_ADC_CHANNEL_8, &mut raw),
                    "CC ADC read",
                )?;
                check(
                    sys::adc_cali_raw_to_voltage(self.calibration, raw, &mut mv),
                    "CC calibrated voltage",
                )?;
            }
            low = low.min(mv);
            high = high.max(mv);
            thread::sleep(Duration::from_millis(10));
        }
        println!("ARRAY NOTE CC calibrated range {low}..{high} mV; bench gate 380..1000 mV.");
        Ok(low >= 380 && high <= 1000 && fault_high())
    }
}

impl Drop for SourceGate {
    fn drop(&mut self) {
        unsafe {
            if !self.calibration.is_null() {
                sys::adc_cali_delete_scheme_curve_fitting(self.calibration);
            }
            if !self.adc.is_null() {
                sys::adc_oneshot_del_unit(self.adc);
            }
        }
    }
}

#[link_section = ".iram1.text"]
unsafe extern "C" fn receive_overflow(
    _channel: sys::i2s_chan_handle_t,
    _event: *mut sys::i2s_event_data_t,
    _context: *mut c_void,
) -> bool {
    RX_OVERFLOW.store(true, Ordering::Relaxed);
    false
}

/// Owns exactly one I2S0 RX channel. Dropping always shuts down the microphone
/// power/clock controls before releasing the channel.
pub struct PdmCapture {
    channel: sys::i2s_chan_handle_t,
    enabled: bool,
    owns_active: bool,
}

impl PdmCapture {
    pub fn start(qualified: bool) -> Result<Self> {
        ensure!(qualified, "microphone source was not qualified");
        ensure!(
            CAPTURE_ACTIVE
                .compare_exchange(false, true, Ordering::AcqRel, Ordering::Acquire)
                .is_ok(),
            "I2S capture already active"
        );
        // Establish cleanup ownership before the first fallible SDK operation.
        let mut capture = Self {
            channel: ptr::null_mut(),
            enabled: false,
            owns_active: true,
        };
        RX_OVERFLOW.store(false, Ordering::Relaxed);
        init_controls()?;
        let channel = sys::i2s_chan_config_t {
            id: sys::i2s_port_t_I2S_NUM_0,
            role: sys::i2s_role_t_I2S_ROLE_MASTER,
            dma_desc_num: 8,
            // IDF 5.5.1 counts two 16-bit slots for this setting, even with
            // four PDM lines: 512 gives 2048 bytes / 128 eight-slot frames.
            dma_frame_num: 512,
            ..Default::default()
        };
        let config = sys::i2s_pdm_rx_config_t {
            clk_cfg: sys::i2s_pdm_rx_clk_config_t {
                sample_rate_hz: 48000,
                clk_src: sys::soc_module_clk_t_SOC_MOD_CLK_PLL_F160M as _,
                mclk_multiple: sys::i2s_mclk_multiple_t_I2S_MCLK_MULTIPLE_256,
                dn_sample_mode: sys::i2s_pdm_dsr_t_I2S_PDM_DSR_8S,
                bclk_div: 16,
            },
            slot_cfg: sys::i2s_pdm_rx_slot_config_t {
                data_bit_width: sys::i2s_data_bit_width_t_I2S_DATA_BIT_WIDTH_16BIT,
                slot_bit_width: sys::i2s_slot_bit_width_t_I2S_SLOT_BIT_WIDTH_AUTO,
                slot_mode: sys::i2s_slot_mode_t_I2S_SLOT_MODE_STEREO,
                slot_mask: sys::i2s_pdm_slot_mask_t_I2S_PDM_LINE_SLOT_ALL,
                data_fmt: sys::i2s_pdm_data_fmt_t_I2S_PDM_DATA_FMT_PCM,
                ..Default::default()
            },
            gpio_cfg: sys::i2s_pdm_rx_gpio_config_t {
                clk: 10,
                __bindgen_anon_1: sys::i2s_pdm_rx_gpio_config_t__bindgen_ty_1 {
                    dins: [5, 6, 7, 15],
                },
                ..Default::default()
            },
        };
        let callbacks = sys::i2s_event_callbacks_t {
            on_recv_q_ovf: Some(receive_overflow),
            ..Default::default()
        };
        unsafe {
            check(
                sys::i2s_new_channel(&channel, ptr::null_mut(), &mut capture.channel),
                "allocate PDM channel",
            )?;
            check(
                sys::i2s_channel_init_pdm_rx_mode(capture.channel, &config),
                "configure four-line PDM RX",
            )?;
            check(
                sys::i2s_channel_register_event_callback(
                    capture.channel,
                    &callbacks,
                    ptr::null_mut(),
                ),
                "PDM overflow callback",
            )?;
            check(
                sys::gpio_set_drive_capability(10, sys::gpio_drive_cap_t_GPIO_DRIVE_CAP_3),
                "PDM clock drive strength",
            )?;
            check(sys::gpio_set_level(MIC_POWER, 1), "microphone power on")?;
            thread::sleep(Duration::from_millis(10));
            ensure!(fault_high(), "microphone fault before clock start");
            check(sys::i2s_channel_enable(capture.channel), "enable PDM RX")?;
            capture.enabled = true;
            check(
                sys::gpio_set_level(CLOCK_DISABLE, 0),
                "microphone clocks on",
            )?;
        }

        // Drain throughout microphone settling. Sleeping here would overflow
        // the short hardware DMA queue before acquisition even starts.
        let mut scratch = [0_u8; READ_BYTES];
        let mut discarded = 0;
        while discarded < 4800 * FRAME_BYTES {
            discarded += capture
                .read(&mut scratch)
                .context("PDM microphone settling")?;
        }
        Ok(capture)
    }

    fn check_input(&self) -> Result<()> {
        ensure!(
            !self.channel.is_null() && self.enabled,
            "PDM capture is not running"
        );
        ensure!(
            !RX_OVERFLOW.load(Ordering::Relaxed),
            "PDM dropped frame: DMA receive queue overflow"
        );
        ensure!(fault_high(), "microphone fault during capture");
        ensure!(!boot_pressed(), "capture aborted by BOOT");
        Ok(())
    }

    /// Fill one aligned block without losing partial SDK reads. Each transfer
    /// is at most 2048 bytes so fault/abort checks remain frequent. An error
    /// invalidates the capture; no partly filled block is reported as complete.
    pub fn read(&mut self, destination: &mut [u8]) -> Result<usize> {
        ensure!(
            !destination.is_empty() && destination.len() % FRAME_BYTES == 0,
            "PDM destination must contain complete 16-byte frames"
        );
        let mut filled = 0;
        while filled < destination.len() {
            self.check_input()?;
            let wanted = (destination.len() - filled).min(READ_BYTES);
            let mut got = 0;
            let status = unsafe {
                // SDK copies from its internal DMA buffers. It does not hold
                // this pointer after return, so external ring memory is valid.
                sys::i2s_channel_read(
                    self.channel,
                    destination[filled..].as_mut_ptr().cast(),
                    wanted,
                    &mut got,
                    1000,
                )
            };
            self.check_input()?;
            check(status, "PDM DMA read")?;
            ensure!(got > 0 && got <= wanted, "invalid PDM DMA read length");
            filled += got;
        }
        Ok(filled)
    }

    pub fn stop(&mut self) -> Result<()> {
        // Explicit stop followed by Drop must not touch a newer capture that
        // may have acquired I2S0 after this object released its ownership.
        if !self.owns_active {
            return Ok(());
        }
        power_off();
        let mut first = sys::ESP_OK;
        if !self.channel.is_null() {
            unsafe {
                if self.enabled {
                    first = sys::i2s_channel_disable(self.channel);
                    if first == sys::ESP_OK {
                        self.enabled = false;
                    }
                }
                let deleted = sys::i2s_del_channel(self.channel);
                if deleted == sys::ESP_OK {
                    self.channel = ptr::null_mut();
                }
                if first == sys::ESP_OK {
                    first = deleted;
                }
            }
        }
        if self.channel.is_null() {
            self.owns_active = false;
            CAPTURE_ACTIVE.store(false, Ordering::Release);
        }
        if RX_OVERFLOW.load(Ordering::Relaxed) {
            bail!("PDM dropped frame: DMA receive queue overflow");
        }
        check(first, "PDM stop")
    }
}

impl Drop for PdmCapture {
    fn drop(&mut self) {
        let _ = self.stop();
    }
}
