//! BMP388 calibration and compensation: the datasheet's floating-point
//! formulas (section 9 / Bosch BMP3_SensorAPI `BMP3_FLOAT_COMPENSATION`),
//! with the same clamps (-40..85 C, 30..125 kPa). The I2C side is in the
//! firmware (`rust-stream/src/env.rs`).

/// Register map and settings used by the firmware.
pub mod reg {
    pub const ADDR: u8 = 0x77;
    pub const CHIP_ID: u8 = 0x00;
    pub const CHIP_ID_BMP388: u8 = 0x50;
    pub const ERR: u8 = 0x02;
    pub const STATUS: u8 = 0x03;
    /// 6 bytes: pressure (24 bit LE), temperature (24 bit LE).
    pub const DATA: u8 = 0x04;
    pub const PWR_CTRL: u8 = 0x1B;
    pub const OSR: u8 = 0x1C;
    pub const ODR: u8 = 0x1D;
    pub const CONFIG: u8 = 0x1F;
    /// 21 bytes NVM_PAR_T1 .. NVM_PAR_P11.
    pub const CALIB: u8 = 0x31;
    pub const CALIB_LEN: usize = 21;
    pub const CMD: u8 = 0x7E;
    pub const SOFT_RESET: u8 = 0xB6;
    /// Pressure x8, temperature x2 oversampling.
    pub const OSR_P8_T2: u8 = 0x03 | (0x01 << 3);
    /// 1.5 Hz output data rate (640 ms; a measurement takes ~21 ms).
    pub const ODR_1_5_HZ: u8 = 0x07;
    /// IIR filter coefficient 3.
    pub const CONFIG_IIR3: u8 = 0x02 << 1;
    /// press_en | temp_en | mode.
    pub const PWR_FORCED: u8 = 0x03 | (0x01 << 4);
    pub const PWR_NORMAL: u8 = 0x03 | (0x03 << 4);
    /// STATUS: both data ready.
    pub const DRDY_BOTH: u8 = (1 << 5) | (1 << 6);
    /// ERR: fatal, command, configuration error.
    pub const ERR_MASK: u8 = 0x07;
}

/// Calibration coefficients as floating-point values (PAR_*).
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Calib {
    pub t1: f64,
    pub t2: f64,
    pub t3: f64,
    pub p1: f64,
    pub p2: f64,
    pub p3: f64,
    pub p4: f64,
    pub p5: f64,
    pub p6: f64,
    pub p7: f64,
    pub p8: f64,
    pub p9: f64,
    pub p10: f64,
    pub p11: f64,
}

/// The raw NVM values (integers as stored), for tests and logging.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Nvm {
    pub t1: u16,
    pub t2: u16,
    pub t3: i8,
    pub p1: i16,
    pub p2: i16,
    pub p3: i8,
    pub p4: i8,
    pub p5: u16,
    pub p6: u16,
    pub p7: i8,
    pub p8: i8,
    pub p9: i16,
    pub p10: i8,
    pub p11: i8,
}

impl Nvm {
    /// Registers 0x31..0x45, little-endian.
    pub fn parse(b: &[u8; reg::CALIB_LEN]) -> Self {
        let u16_at = |i: usize| u16::from_le_bytes([b[i], b[i + 1]]);
        Self {
            t1: u16_at(0),
            t2: u16_at(2),
            t3: b[4] as i8,
            p1: u16_at(5) as i16,
            p2: u16_at(7) as i16,
            p3: b[9] as i8,
            p4: b[10] as i8,
            p5: u16_at(11),
            p6: u16_at(13),
            p7: b[15] as i8,
            p8: b[16] as i8,
            p9: u16_at(17) as i16,
            p10: b[19] as i8,
            p11: b[20] as i8,
        }
    }

    /// Datasheet 9.1 / Bosch `parse_calib_data` (float).
    pub fn calib(&self) -> Calib {
        let p2 = |e: i32| 2f64.powi(e);
        Calib {
            t1: self.t1 as f64 / p2(-8),
            t2: self.t2 as f64 / p2(30),
            t3: self.t3 as f64 / p2(48),
            p1: (self.p1 as f64 - 16384.0) / p2(20),
            p2: (self.p2 as f64 - 16384.0) / p2(29),
            p3: self.p3 as f64 / p2(32),
            p4: self.p4 as f64 / p2(37),
            p5: self.p5 as f64 / p2(-3),
            p6: self.p6 as f64 / p2(6),
            p7: self.p7 as f64 / p2(8),
            p8: self.p8 as f64 / p2(15),
            p9: self.p9 as f64 / p2(48),
            p10: self.p10 as f64 / p2(48),
            p11: self.p11 as f64 / p2(65),
        }
    }
}

/// Uncompensated (pressure, temperature) from the 6 DATA bytes.
pub fn parse_data(b: &[u8; 6]) -> (u32, u32) {
    let p = b[0] as u32 | (b[1] as u32) << 8 | (b[2] as u32) << 16;
    let t = b[3] as u32 | (b[4] as u32) << 8 | (b[5] as u32) << 16;
    (p, t)
}

impl Calib {
    /// Temperature (deg C) = t_lin, clamped to -40..85.
    pub fn temperature(&self, raw_t: u32) -> f64 {
        let d1 = raw_t as f64 - self.t1;
        let d2 = d1 * self.t2;
        (d2 + d1 * d1 * self.t3).clamp(-40.0, 85.0)
    }

    /// Pressure (Pa) at temperature `t_lin`, clamped to 30..125 kPa.
    pub fn pressure(&self, raw_p: u32, t_lin: f64) -> f64 {
        let p = raw_p as f64;
        let out1 = self.p5 + self.p6 * t_lin + self.p7 * t_lin.powi(2) + self.p8 * t_lin.powi(3);
        let out2 = p * (self.p1 + self.p2 * t_lin + self.p3 * t_lin.powi(2) + self.p4 * t_lin.powi(3));
        let d4 = p * p * (self.p9 + self.p10 * t_lin) + p.powi(3) * self.p11;
        (out1 + out2 + d4).clamp(30_000.0, 125_000.0)
    }

    /// (deg C, Pa) from raw readings.
    pub fn compensate(&self, raw_p: u32, raw_t: u32) -> (f64, f64) {
        let t = self.temperature(raw_t);
        (t, self.pressure(raw_p, t))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A realistic NVM block (values in the range of real BMP388 parts).
    fn nvm_bytes() -> [u8; 21] {
        let mut b = [0u8; 21];
        let put16 = |b: &mut [u8; 21], i: usize, v: u16| b[i..i + 2].copy_from_slice(&v.to_le_bytes());
        put16(&mut b, 0, 27536); // T1
        put16(&mut b, 2, 19300); // T2
        b[4] = (-7i8) as u8; // T3
        put16(&mut b, 5, (-1453i16) as u16); // P1
        put16(&mut b, 7, (-2400i16) as u16); // P2
        b[9] = 35; // P3
        b[10] = 0; // P4
        put16(&mut b, 11, 26300); // P5
        put16(&mut b, 13, 30500); // P6
        b[15] = 3; // P7
        b[16] = (-6i8) as u8; // P8
        put16(&mut b, 17, 15000); // P9
        b[19] = 10; // P10
        b[20] = (-60i8) as u8; // P11
        b
    }

    /// Bosch's integer compensation (BMP3_SensorAPI, non-float path):
    /// an independent implementation to check the float path against.
    /// Returns (0.01 C, 0.01 Pa).
    fn bosch_integer(n: &Nvm, raw_p: u32, raw_t: u32) -> (i64, u64) {
        let pd1 = raw_t as i64 - 256 * n.t1 as i64;
        let pd2 = n.t2 as i64 * pd1;
        let pd3 = pd1 * pd1;
        let pd4 = pd3 * n.t3 as i64;
        let pd5 = pd2 * 262144 + pd4;
        let t_lin = pd5 / 4294967296;
        let comp_t = t_lin * 25 / 16384;
        let up = raw_p as i64;
        let pd1 = t_lin * t_lin;
        let pd2 = pd1 / 64;
        let pd3 = pd2 * t_lin / 256;
        let pd4 = n.p8 as i64 * pd3 / 32;
        let pd5 = n.p7 as i64 * pd1 * 16;
        let pd6 = n.p6 as i64 * t_lin * 4194304;
        let offset = n.p5 as i64 * 140737488355328 + pd4 + pd5 + pd6;
        let pd2 = n.p4 as i64 * pd3 / 32;
        let pd4 = n.p3 as i64 * pd1 * 4;
        let pd5 = (n.p2 as i64 - 16384) * t_lin * 2097152;
        let sensitivity = (n.p1 as i64 - 16384) * 70368744177664 + pd2 + pd4 + pd5;
        let pd1 = sensitivity / 16777216 * up;
        let pd2 = n.p10 as i64 * t_lin;
        let pd3 = pd2 + 65536 * n.p9 as i64;
        let pd4 = pd3 * up / 8192;
        let pd5 = up * (pd4 / 10) / 512 * 10;
        let pd6 = up * up;
        let pd2 = n.p11 as i64 * pd6 / 65536;
        let pd3 = pd2 * up / 128;
        let pd4 = offset / 4 + pd1 + pd5 + pd3;
        (comp_t, (pd4 as u64) * 25 / 1099511627776)
    }

    #[test]
    fn nvm_parse_signedness_and_scaling() {
        let n = Nvm::parse(&nvm_bytes());
        assert_eq!((n.t1, n.t2, n.t3), (27536, 19300, -7));
        assert_eq!((n.p1, n.p2, n.p3, n.p4, n.p5, n.p6), (-1453, -2400, 35, 0, 26300, 30500));
        assert_eq!((n.p7, n.p8, n.p9, n.p10, n.p11), (3, -6, 15000, 10, -60));
        let c = n.calib();
        assert_eq!(c.t1, 27536.0 * 256.0);
        assert_eq!(c.t2, 19300.0 / 1073741824.0);
        assert_eq!(c.p1, (-1453.0 - 16384.0) / 1048576.0);
        assert_eq!(c.p5, 26300.0 * 8.0);
        assert_eq!(c.p11, -60.0 / 36893488147419103232.0);
        assert_eq!(parse_data(&[0x56, 0x34, 0x12, 0xab, 0x89, 0x67]), (0x123456, 0x6789ab));
    }

    #[test]
    fn float_compensation_matches_bosch_integer_path() {
        let n = Nvm::parse(&nvm_bytes());
        let c = n.calib();
        let mut worst = (0f64, 0f64);
        let mut compared = 0;
        // Raw temperatures for ~5..45 C; raw pressures across the range.
        for raw_t in (7_200_000..9_000_000).step_by(37_123) {
            for raw_p in (5_000_000..8_000_000).step_by(211_111) {
                let (t, p) = c.compensate(raw_p, raw_t);
                let (ti, pi) = bosch_integer(&n, raw_p, raw_t);
                if t <= -40.0 || t >= 85.0 || p <= 30_000.0 || p >= 125_000.0 {
                    continue; // clamped differently by design (integer path clamps in its own units)
                }
                compared += 1;
                worst.0 = worst.0.max((t - ti as f64 / 100.0).abs());
                worst.1 = worst.1.max((p - pi as f64 / 100.0).abs());
            }
        }
        assert!(compared > 300, "only {compared} unclamped points");
        eprintln!("{compared} points; max |float - integer|: {:.4} C, {:.3} Pa", worst.0, worst.1);
        assert!(worst.0 < 0.011, "temperature differs by {} C", worst.0);
        assert!(worst.1 < 1.0, "pressure differs by {} Pa", worst.1);
        // A typical room reading lands in a plausible place.
        let (t, p) = c.compensate(6_500_000, 8_440_000);
        assert!((20.0..30.0).contains(&t), "t {t}");
        assert!((90_000.0..110_000.0).contains(&p), "p {p}");
    }

    #[test]
    fn clamps_like_bosch() {
        let c = Nvm::parse(&nvm_bytes()).calib();
        assert_eq!(c.temperature(0), -40.0);
        assert_eq!(c.temperature(0xff_ffff), 85.0);
        let p = c.pressure(0, 25.0);
        assert!((30_000.0..=125_000.0).contains(&p));
    }

    #[test]
    fn register_settings() {
        assert_eq!(reg::OSR_P8_T2, 0x0B);
        assert_eq!(reg::CONFIG_IIR3, 0x04);
        assert_eq!(reg::PWR_NORMAL, 0x33);
        assert_eq!(reg::PWR_FORCED, 0x13);
        // Measurement time (datasheet 3.9.2) fits the 640 ms ODR period.
        let t_us = 234 + (392 + 8 * 2020) + (163 + 2 * 2020);
        assert!(t_us < 640_000 && t_us < 25_000);
    }
}
