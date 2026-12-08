//! Is the set of call directions good enough for a well-conditioned
//! calibration? Combines a direction-cell census on the hemisphere with the
//! solver's predicted precision at those directions (the real arbiter: the
//! z-offset of a mic and its delay are only separable if elevations vary,
//! horizontal offsets need azimuth spread). `session::assess_coverage` adds
//! the "reflections" check from the surface-echo detector
//! ([`surface_check`]) and the per-port "channels" check. Calls from below
//! the array plane count in the low band (a "below" band would be needed to
//! guide a tilted-array run).

use serde::{Deserialize, Serialize};

/// Elevation bands (deg) and the number of azimuth sectors in each.
pub const BANDS: [(f64, f64, usize, &str); 3] = [
    (0.0, 30.0, 8, "low (0-30 deg above the array)"),
    (30.0, 55.0, 8, "middle (30-55 deg)"),
    (55.0, 90.0, 4, "high (55-90 deg, overhead)"),
];

/// Sides relative to the array frame: +X right, +Y rear, -Y front (the side
/// with the two front stand rods), seen from above.
pub fn side_name(az: f64) -> &'static str {
    const NAMES: [&str; 8] = ["right (+X)", "rear-right", "rear (+Y)", "rear-left", "left (-X)", "front-left", "front (-Y)", "front-right"];
    NAMES[(((az + 22.5).rem_euclid(360.0)) / 45.0) as usize % 8]
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct CoverageConfig {
    pub min_calls: usize,
    pub min_cell_fraction: f64,
    pub min_per_band: usize,
    pub max_sigma_pos_mm: f64,
    pub max_sigma_delay_us: f64,
    pub max_outlier_fraction: f64,
}

impl Default for CoverageConfig {
    fn default() -> Self {
        Self { min_calls: 30, min_cell_fraction: 0.75, min_per_band: 5, max_sigma_pos_mm: 0.5, max_sigma_delay_us: 2.0, max_outlier_fraction: 0.25 }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Cell {
    pub band: usize,
    pub el_lo: f64,
    pub el_hi: f64,
    pub az_lo: f64,
    pub az_hi: f64,
    pub count: usize,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Check {
    pub name: String,
    pub ok: bool,
    pub detail: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "snake_case")]
pub enum Verdict {
    Collecting,
    Almost,
    Good,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Coverage {
    pub cells: Vec<Cell>,
    pub n_calls: usize,
    pub cells_hit: usize,
    pub band_counts: [usize; 3],
    pub predicted_sigma_pos_mm: Option<f64>,
    pub predicted_sigma_delay_us: Option<f64>,
    pub checks: Vec<Check>,
    pub verdict: Verdict,
    /// 0..100, for a progress bar.
    pub score: f64,
    pub next_hint: Option<String>,
    pub missing: Vec<String>,
    /// Estimated total calls for the precision target (same direction spread).
    pub calls_needed: Option<usize>,
}

pub fn make_cells() -> Vec<Cell> {
    let mut v = Vec::new();
    for (b, &(lo, hi, n, _)) in BANDS.iter().enumerate() {
        let w = 360.0 / n as f64;
        let offset = if n == 8 { -22.5 } else { 0.0 };
        for s in 0..n {
            v.push(Cell { band: b, el_lo: lo, el_hi: hi, az_lo: offset + s as f64 * w, az_hi: offset + (s + 1) as f64 * w, count: 0 });
        }
    }
    v
}

fn cell_of(cells: &[Cell], az: f64, el: f64) -> Option<usize> {
    let el = el.clamp(0.0, 90.0);
    cells.iter().position(|c| {
        let a = (az - c.az_lo).rem_euclid(360.0);
        el >= c.el_lo && (el < c.el_hi || (c.el_hi >= 90.0 && el <= 90.0)) && a < c.az_hi - c.az_lo
    })
}

/// `dirs`: (azimuth, elevation) of accepted calls. `predicted`: solver
/// predicted (max position sigma mm, max delay sigma us) at those directions.
/// `outlier_fraction`: from the latest solve, if any. `reflection`: median
/// over calls of (largest differential arrival shift caused by reflection
/// gating, pair sigma), both us. The shift is per channel, gated minus
/// ungated arrival, with the call's common shift (median over channels)
/// removed: multipath at the source (phone body, hand) shifts every channel
/// alike and cancels in the TDOAs, while a reflector close under the ports
/// delays its echo differently for low and tall ports. A median shift above
/// max(0.6 us, 3 x pair sigma) means such an echo overlaps the direct sound
/// (in simulation: a hard surface ~10-15 cm under the ports, biasing
/// positions by 0.1-0.4 mm while the statistical sigma stays small), so the
/// sample is not called good.
pub fn assess(
    dirs: &[(f64, f64)],
    last: Option<(f64, f64)>,
    predicted: Option<(f64, f64)>,
    outlier_fraction: Option<f64>,
    reflection: Option<(f64, f64)>,
    cfg: &CoverageConfig,
) -> Coverage {
    let mut cells = make_cells();
    let mut band_counts = [0usize; 3];
    for &(az, el) in dirs {
        if let Some(i) = cell_of(&cells, az, el) {
            cells[i].count += 1;
            band_counts[cells[i].band] += 1;
        }
    }
    let hit = cells.iter().filter(|c| c.count > 0).count();
    let frac = hit as f64 / cells.len() as f64;
    let mut checks = vec![
        Check { name: "calls".into(), ok: dirs.len() >= cfg.min_calls, detail: format!("{} of {} accepted calls", dirs.len(), cfg.min_calls) },
        Check {
            name: "directions".into(),
            ok: frac >= cfg.min_cell_fraction,
            detail: format!("{hit} of {} sky cells covered (need {:.0}%)", cells.len(), 100.0 * cfg.min_cell_fraction),
        },
        Check {
            name: "elevations".into(),
            ok: band_counts.iter().all(|&n| n >= cfg.min_per_band),
            detail: format!("low/middle/high: {}/{}/{} (need {} each)", band_counts[0], band_counts[1], band_counts[2], cfg.min_per_band),
        },
    ];
    let mut calls_needed = None;
    match predicted {
        Some((sp, sd)) => {
            let ok = sp <= cfg.max_sigma_pos_mm && sd <= cfg.max_sigma_delay_us;
            // Precision improves ~ 1/sqrt(calls) at a fixed direction spread.
            let factor = (sp / cfg.max_sigma_pos_mm).powi(2).max((sd / cfg.max_sigma_delay_us).powi(2));
            let need = (dirs.len() as f64 * factor).ceil() as usize;
            if !ok {
                calls_needed = Some(need);
            }
            checks.push(Check {
                name: "precision".into(),
                ok,
                detail: format!(
                    "predicted worst mic sigma {sp:.2} mm (need <= {:.2}), delay {sd:.2} us (need <= {:.1}){}",
                    cfg.max_sigma_pos_mm,
                    cfg.max_sigma_delay_us,
                    if ok { String::new() } else { format!("; about {need} calls needed at this noise level") }
                ),
            })
        }
        None => checks.push(Check { name: "precision".into(), ok: false, detail: "not enough calls to predict precision yet".into() }),
    }
    if let Some(of) = outlier_fraction {
        checks.push(Check {
            name: "consistency".into(),
            ok: of <= cfg.max_outlier_fraction,
            detail: format!("{:.0}% of arrivals are outliers (reflections?), need <= {:.0}%", 100.0 * of, 100.0 * cfg.max_outlier_fraction),
        });
    }
    if let Some((shift, pair_sigma)) = reflection {
        let limit = (3.0 * pair_sigma).max(0.6);
        checks.push(Check {
            name: "reflections".into(),
            ok: shift <= limit,
            detail: if shift <= limit {
                format!("no strong early echo ({shift:.2} us gating shift)")
            } else {
                format!("early echoes shift arrivals by {shift:.2} us (limit {limit:.2}): a hard surface close under the array? Raise it 25-40 cm or put a towel under it")
            },
        });
    }
    let all_ok = checks.iter().all(|c| c.ok);
    let verdict = judge(&checks, dirs.len(), cfg);
    let precision_score = match predicted {
        Some((sp, sd)) => (cfg.max_sigma_pos_mm / sp).min(cfg.max_sigma_delay_us / sd).min(1.0),
        None => 0.0,
    };
    let score = 100.0
        * (0.3 * (dirs.len() as f64 / cfg.min_calls as f64).min(1.0)
            + 0.35 * (frac / cfg.min_cell_fraction).min(1.0)
            + 0.35 * precision_score);
    // Guidance: nearest empty cell to the last position, else the least-filled.
    let centre = |c: &Cell| ((c.az_lo + c.az_hi) / 2.0, (c.el_lo + c.el_hi) / 2.0);
    let describe = |c: &Cell| {
        let (az, _) = centre(c);
        if c.band == 2 {
            format!("{} {}", BANDS[c.band].3, side_name(az))
        } else {
            format!("{} on the {} side", BANDS[c.band].3, side_name(az))
        }
    };
    let empties: Vec<&Cell> = cells.iter().filter(|c| c.count == 0).collect();
    let next = if empties.is_empty() {
        cells.iter().min_by_key(|c| c.count)
    } else {
        let (laz, lel) = last.unwrap_or((270.0, 20.0));
        let lu = crate::geometry::unit_from_az_el(laz, lel);
        empties.iter().copied().min_by(|a, b| {
            let (aa, ae) = centre(a);
            let (ba, be) = centre(b);
            let da = crate::geometry::angle_between_deg(lu, crate::geometry::unit_from_az_el(aa, ae));
            let db = crate::geometry::angle_between_deg(lu, crate::geometry::unit_from_az_el(ba, be));
            da.partial_cmp(&db).unwrap()
        })
    };
    let next_hint = if all_ok { None } else { next.map(describe) };
    let missing = empties.iter().map(|c| describe(c)).collect();
    Coverage {
        cells,
        n_calls: dirs.len(),
        cells_hit: hit,
        band_counts,
        predicted_sigma_pos_mm: predicted.map(|p| p.0),
        predicted_sigma_delay_us: predicted.map(|p| p.1),
        checks,
        verdict,
        score,
        next_hint,
        missing,
        calls_needed,
    }
}

/// Echo strength (relative to the direct sound, coherent over the ports) at
/// which a surface under the ports fails the "reflections" check.
pub const SURFACE_ECHO_LIMIT: f64 = 0.25;
/// Surfaces further below than this are harmless (their echo trails the
/// direct sound by more than the reflection gate).
pub const SURFACE_MAX_MM: f64 = 250.0;

/// The "reflections" check from each accepted call's surface-echo estimate
/// (height mm, relative amplitude; see `tdoa::Arrivals::surface_echo`):
/// the median amplitude over the calls that could see such an echo, and the
/// median height of those. `None` with fewer than 8 such calls.
pub fn surface_check(echoes: &[(f64, f64)], gating_shift_us: Option<f64>) -> Option<Check> {
    if echoes.len() < 8 {
        return None;
    }
    let med = |mut v: Vec<f64>| {
        v.sort_by(|a, b| a.partial_cmp(b).unwrap());
        v[v.len() / 2]
    };
    let strength = med(echoes.iter().map(|e| e.1).collect());
    let h = med(echoes.iter().map(|e| e.0).collect());
    let ok = strength < SURFACE_ECHO_LIMIT || h > SURFACE_MAX_MM;
    let shift = gating_shift_us.map(|s| format!("; gating shift {s:.2} us")).unwrap_or_default();
    Some(Check {
        name: "reflections".into(),
        ok,
        detail: if ok {
            format!("no strong surface echo under the array (strongest at ~{:.0} cm: {:.0}% of the direct sound{shift})", h / 10.0, 100.0 * strength)
        } else {
            format!(
                "a surface about {:.0} cm under the ports echoes {:.0}% of the sound (limit {:.0}%){shift}: raise the array 25-40 cm, put a towel under it, or set the surface option",
                h / 10.0,
                100.0 * strength,
                100.0 * SURFACE_ECHO_LIMIT
            )
        },
    })
}

fn judge(checks: &[Check], n_calls: usize, cfg: &CoverageConfig) -> Verdict {
    let n_ok = checks.iter().filter(|c| c.ok).count();
    if n_ok == checks.len() {
        Verdict::Good
    } else if n_calls >= cfg.min_calls / 2 && n_ok + 1 >= checks.len() {
        Verdict::Almost
    } else {
        Verdict::Collecting
    }
}

/// Recompute the verdict after checks were added to `cov.checks`.
pub fn rejudge(cov: &mut Coverage, cfg: &CoverageConfig) {
    cov.verdict = judge(&cov.checks, cov.n_calls, cfg);
    if cov.verdict != Verdict::Good && cov.next_hint.is_none() {
        cov.next_hint = cov.checks.iter().find(|c| !c.ok).map(|c| c.detail.clone());
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn cells_partition_the_hemisphere() {
        let cells = make_cells();
        assert_eq!(cells.len(), 20);
        for az in (0..360).step_by(7) {
            for el in (0..=90).step_by(5) {
                assert!(cell_of(&cells, az as f64, el as f64).is_some(), "{az} {el}");
            }
        }
        assert_eq!(side_name(0.0), "right (+X)");
        assert_eq!(side_name(270.0), "front (-Y)");
        assert_eq!(side_name(350.0), "right (+X)");
    }
    #[test]
    fn verdicts() {
        let cfg = CoverageConfig::default();
        let few: Vec<(f64, f64)> = (0..10).map(|i| (i as f64 * 10.0, 40.0)).collect();
        let c = assess(&few, None, None, None, None, &cfg);
        assert_eq!(c.verdict, Verdict::Collecting);
        assert!(c.next_hint.is_some());
        let mut many = Vec::new();
        for k in 0..60 {
            let az = (k as f64 * 47.0) % 360.0;
            let el = [15.0, 42.0, 70.0][k % 3];
            many.push((az, el));
        }
        let c = assess(&many, Some((10.0, 10.0)), Some((0.3, 1.0)), Some(0.05), Some((0.1, 0.1)), &cfg);
        assert_eq!(c.verdict, Verdict::Good, "{:?}", c.checks);
        let echo = assess(&many, Some((10.0, 10.0)), Some((0.3, 1.0)), Some(0.05), Some((0.8, 0.1)), &cfg);
        assert_ne!(echo.verdict, Verdict::Good);
        assert_eq!(c.verdict, Verdict::Good, "{:?}", c.checks);
        assert!(c.score > 99.0);
    }
}
