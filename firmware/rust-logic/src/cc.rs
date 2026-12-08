//! CC supply-sense statistics and the in-capture check verdict.
//!
//! The pre-start gate stays strict: every one of 64 samples, taken with the
//! mics off, must be in the window. While capturing, single samples dip when
//! Wi-Fi transmits (on the E7 on a Pi USB-A port, 16-sample ranges such as
//! 80..191 mV against a steady 187..191 mV), so the in-capture check judges
//! the **median** of its 16 samples against the window. A real supply loss or
//! unplug moves all samples, and with them the median. Samples outside the
//! window in a check whose median passes are counted as outliers, not logged.

/// Minimum, median and maximum of one batch of CC readings (mV).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct CcStats {
    pub min_mv: i32,
    pub med_mv: i32,
    pub max_mv: i32,
    pub n: usize,
}

impl CcStats {
    /// Statistics of `samples` (sorted in place). None if empty. The median
    /// of an even count is the mean of the two middle samples (rounded down).
    pub fn of(samples: &mut [i32]) -> Option<Self> {
        if samples.is_empty() {
            return None;
        }
        samples.sort_unstable();
        let n = samples.len();
        let med = if n % 2 == 1 { samples[n / 2] } else { ((samples[n / 2 - 1] as i64 + samples[n / 2] as i64) / 2) as i32 };
        Some(Self { min_mv: samples[0], med_mv: med, max_mv: samples[n - 1], n })
    }

    /// Strict test (pre-start gate): every sample in the window.
    pub fn all_in(&self, (lo, hi): (i32, i32)) -> bool {
        self.min_mv >= lo && self.max_mv <= hi
    }

    /// In-capture test: the median in the window.
    pub fn median_in(&self, (lo, hi): (i32, i32)) -> bool {
        self.med_mv >= lo && self.med_mv <= hi
    }
}

/// Outcome of one in-capture attempt.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Verdict {
    /// Median in the window; `outliers` samples were outside it.
    Pass { outliers: u32 },
    /// Median outside the window.
    Fail,
}

/// Judge one in-capture batch (`samples` is sorted in place).
pub fn judge_capture(samples: &mut [i32], window: (i32, i32)) -> (Option<CcStats>, Verdict) {
    let Some(st) = CcStats::of(samples) else { return (None, Verdict::Fail) };
    if !st.median_in(window) {
        return (Some(st), Verdict::Fail);
    }
    let outliers = samples.iter().filter(|&&v| v < window.0 || v > window.1).count() as u32;
    (Some(st), Verdict::Pass { outliers })
}

#[cfg(test)]
mod tests {
    use super::*;

    const USB_DEFAULT: (i32, i32) = (150, 1000);
    const USBC: (i32, i32) = (380, 1000);

    fn steady(base: i32) -> Vec<i32> {
        // 16 readings around a steady level (as 187..191 mV on the Pi).
        (0..16).map(|i| base + (i % 5) as i32 - 2).collect()
    }

    #[test]
    fn one_to_three_outliers_pass_and_are_counted() {
        // Patterns from the 0.2.3 log: 96..198, 80..191, 137..189, 149..190.
        for (k, low) in [(1usize, 96), (1, 80), (2, 137), (3, 149), (3, 0)] {
            let mut s = steady(189);
            s[15] = 198; // a high sample too, still inside the window
            for j in 0..k {
                s[3 + 4 * j] = low;
            }
            let (st, v) = judge_capture(&mut s, USB_DEFAULT);
            let st = st.unwrap();
            assert_eq!(st.min_mv, low.min(187));
            assert!((187..=191).contains(&st.med_mv), "median {}", st.med_mv);
            assert_eq!(v, Verdict::Pass { outliers: k as u32 }, "{k} x {low} mV");
            // The strict (gate) test would have failed.
            assert!(!st.all_in(USB_DEFAULT));
        }
        // Spikes above the window are outliers too.
        let mut s = steady(450);
        s[0] = 1200;
        assert_eq!(judge_capture(&mut s, USBC).1, Verdict::Pass { outliers: 1 });
    }

    #[test]
    fn sustained_drop_or_rise_fails() {
        // Unplugged / supply lost: all samples low.
        for level in [0, 20, 95, 140, 149] {
            let mut s = steady(level.max(2));
            assert_eq!(judge_capture(&mut s, USB_DEFAULT).1, Verdict::Fail, "{level} mV");
        }
        // A usb-default source under the usbc window fails there.
        assert_eq!(judge_capture(&mut steady(189), USBC).1, Verdict::Fail);
        // All high.
        assert_eq!(judge_capture(&mut steady(1100), USBC).1, Verdict::Fail);
        // Most samples low (a real dip, not a glitch): 9 of 16 below.
        let mut s = steady(189);
        for v in s.iter_mut().take(9) {
            *v = 60;
        }
        assert_eq!(judge_capture(&mut s, USB_DEFAULT).1, Verdict::Fail);
        // No samples (ADC failure upstream) never passes.
        assert_eq!(judge_capture(&mut [], USB_DEFAULT).1, Verdict::Fail);
    }

    #[test]
    fn stats_and_strict_test() {
        let mut s = vec![5, 1, 9, 3];
        let st = CcStats::of(&mut s).unwrap();
        assert_eq!((st.min_mv, st.med_mv, st.max_mv, st.n), (1, 4, 9, 4));
        let st = CcStats::of(&mut [7, 3, 5]).unwrap();
        assert_eq!(st.med_mv, 5);
        assert!(CcStats::of(&mut steady(440)).unwrap().all_in(USBC));
        assert!(CcStats::of(&mut []).is_none());
    }
}
