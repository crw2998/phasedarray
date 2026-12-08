//! Onboard BMP388 (U24, I2C 0x77, SDA=GPIO1, SCL=GPIO2, external pull-ups,
//! 100 kHz as in the bring-up) for the speed of sound.
//!
//! Uses esp-idf-hal's I2C driver (ESP-IDF's legacy i2c driver). The legacy
//! driver's object is linked into this firmware anyway, and its start-up
//! check aborts if the new `i2c_master` driver is linked too, so the
//! bring-up's `i2c_master` calls are not used here.
//!
//! * Datasheet floating-point compensation (`pacal_fw_logic::bmp388`,
//!   host-tested against Bosch's integer path).
//! * Pressure x8 / temperature x2 oversampling, IIR coefficient 3, normal
//!   mode at 1.5 Hz. Read once a second from the main loop (core 0), never
//!   from the capture threads.
//! * One forced measurement at boot, before Wi-Fi starts: `temp_boot_c`. The
//!   board warms the sensor (ESP32 Wi-Fi, 3.3 V buck); no correction is
//!   applied here, the server holds the offset.
//! * A missing or failing sensor is logged once; telemetry then reports
//!   `env: null`.

use crate::{now_ms, Status};
use esp_idf_svc::hal::gpio::{InputPin, OutputPin};
use esp_idf_svc::hal::i2c::{I2c, I2cConfig, I2cDriver};
use esp_idf_svc::hal::units::FromValueType;
use pacal_fw_logic::bmp388::{parse_data, reg, Calib, Nvm};
use std::sync::atomic::Ordering;

/// Transaction timeout (ticks = ms at 1 kHz).
const TIMEOUT: u32 = 50;

pub struct Bmp388 {
    i2c: I2cDriver<'static>,
    calib: Calib,
}

impl Bmp388 {
    fn read(&mut self, r: u8, buf: &mut [u8]) -> Result<(), String> {
        self.i2c.write_read(reg::ADDR, &[r], buf, TIMEOUT).map_err(|e| format!("I2C read: {e}"))
    }

    fn write(&mut self, r: u8, v: u8) -> Result<(), String> {
        self.i2c.write(reg::ADDR, &[r, v], TIMEOUT).map_err(|e| format!("I2C write: {e}"))
    }

    /// Bus, chip id, soft reset, calibration, configuration.
    pub fn init(i2c: impl I2c + 'static, sda: impl InputPin + OutputPin + 'static, scl: impl InputPin + OutputPin + 'static) -> Result<Self, String> {
        // External board pull-ups (as the bring-up): internal ones off.
        let cfg = I2cConfig::new().baudrate(100.kHz().into()).sda_enable_pullup(false).scl_enable_pullup(false);
        let i2c = I2cDriver::new(i2c, sda, scl, &cfg).map_err(|e| format!("I2C driver: {e}"))?;
        let mut me = Self { i2c, calib: Nvm::parse(&[0; reg::CALIB_LEN]).calib() };
        let mut id = [0u8];
        me.read(reg::CHIP_ID, &mut id)?;
        if id[0] != reg::CHIP_ID_BMP388 {
            return Err(format!("CHIP_ID 0x{:02x} (expected 0x50)", id[0]));
        }
        me.write(reg::CMD, reg::SOFT_RESET)?;
        std::thread::sleep(std::time::Duration::from_millis(10));
        let mut nvm = [0u8; reg::CALIB_LEN];
        me.read(reg::CALIB, &mut nvm)?;
        me.calib = Nvm::parse(&nvm).calib();
        me.write(reg::OSR, reg::OSR_P8_T2)?;
        me.write(reg::ODR, reg::ODR_1_5_HZ)?;
        me.write(reg::CONFIG, reg::CONFIG_IIR3)?;
        Ok(me)
    }

    fn check_err(&mut self) -> Result<(), String> {
        let mut e = [0u8];
        self.read(reg::ERR, &mut e)?;
        if e[0] & reg::ERR_MASK != 0 {
            return Err(format!("ERR_REG 0x{:02x}", e[0]));
        }
        Ok(())
    }

    /// (deg C, Pa) from the latest data registers.
    pub fn sample(&mut self) -> Result<(f64, f64), String> {
        let mut d = [0u8; 6];
        self.read(reg::DATA, &mut d)?;
        let (p, t) = parse_data(&d);
        if p == 0 || t == 0 {
            return Err("no data yet".into());
        }
        Ok(self.calib.compensate(p, t))
    }

    /// One forced measurement (~21 ms), then normal mode.
    pub fn forced_then_normal(&mut self) -> Result<(f64, f64), String> {
        self.write(reg::PWR_CTRL, reg::PWR_FORCED)?;
        let mut st = [0u8];
        let t0 = now_ms();
        loop {
            std::thread::sleep(std::time::Duration::from_millis(5));
            self.read(reg::STATUS, &mut st)?;
            if st[0] & reg::DRDY_BOTH == reg::DRDY_BOTH {
                break;
            }
            if now_ms() - t0 > 200 {
                return Err("forced measurement timeout".into());
            }
        }
        let r = self.sample();
        self.write(reg::PWR_CTRL, reg::PWR_NORMAL)?;
        self.check_err()?;
        r
    }
}

fn store(status: &Status, t: f64, p: f64) {
    status.env_temp_c.store((t as f32).to_bits(), Ordering::Relaxed);
    status.env_p_pa.store((p as f32).to_bits(), Ordering::Relaxed);
    status.env_at_ms.store(now_ms() as u32, Ordering::Relaxed);
    status.env_valid.store(true, Ordering::Relaxed);
}

/// Sensor state for the main loop.
pub struct Env {
    dev: Option<Bmp388>,
    failures: u32,
    last_ms: u64,
}

impl Env {
    /// At boot, before Wi-Fi starts: init and the first (boot) reading.
    pub fn start(status: &Status, i2c: impl I2c + 'static, sda: impl InputPin + OutputPin + 'static, scl: impl InputPin + OutputPin + 'static) -> Self {
        match Bmp388::init(i2c, sda, scl).and_then(|mut d| d.forced_then_normal().map(|r| (d, r))) {
            Ok((dev, (t, p))) => {
                store(status, t, p);
                status.env_boot_c.store((t as f32).to_bits(), Ordering::Relaxed);
                status.env_boot_at_ms.store(now_ms() as u32, Ordering::Relaxed);
                status.env_boot_valid.store(true, Ordering::Relaxed);
                println!("PACAL BMP388: {t:.2} C, {:.1} hPa at boot (before Wi-Fi)", p / 100.0);
                Self { dev: Some(dev), failures: 0, last_ms: now_ms() }
            }
            Err(e) => {
                log_warn!("BMP388 not available ({e}); env reported as null");
                Self { dev: None, failures: 0, last_ms: now_ms() }
            }
        }
    }

    /// Call from the main loop; samples about once a second.
    pub fn poll(&mut self, status: &Status) {
        let now = now_ms();
        if now - self.last_ms < 1000 {
            return;
        }
        self.last_ms = now;
        let Some(dev) = self.dev.as_mut() else { return };
        match dev.sample() {
            Ok((t, p)) => {
                if self.failures >= 5 {
                    log_info!("BMP388 readings back");
                }
                self.failures = 0;
                store(status, t, p);
            }
            Err(e) => {
                self.failures += 1;
                if self.failures == 5 {
                    status.env_valid.store(false, Ordering::Relaxed);
                    log_warn!("BMP388 read failing ({e}); env reported as null");
                }
            }
        }
    }
}

/// (temp C, pressure Pa, age ms) if valid.
pub fn current(status: &Status) -> Option<(f32, f32, u64)> {
    if !status.env_valid.load(Ordering::Relaxed) {
        return None;
    }
    let t = f32::from_bits(status.env_temp_c.load(Ordering::Relaxed));
    let p = f32::from_bits(status.env_p_pa.load(Ordering::Relaxed));
    let age = now_ms().saturating_sub(status.env_at_ms.load(Ordering::Relaxed) as u64);
    Some((t, p, age))
}

/// Temperature at boot (before Wi-Fi), and when it was taken (ms).
pub fn boot(status: &Status) -> Option<(f32, u32)> {
    status
        .env_boot_valid
        .load(Ordering::Relaxed)
        .then(|| (f32::from_bits(status.env_boot_c.load(Ordering::Relaxed)), status.env_boot_at_ms.load(Ordering::Relaxed)))
}
