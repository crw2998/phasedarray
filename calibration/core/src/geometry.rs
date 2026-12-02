//! Array geometry: CAD nominal acoustic-port coordinates, the stream channel
//! <-> controller port <-> fixture station mapping, sound speed, and the gauge
//! (array frame) used by the solver.
//!
//! Frame: the fixture CAD frame (long-05), millimetres. The bundled nominal is
//! the v9 builder's `as-built-microphone-coordinates.csv`: Cole's printed frame
//! (da116f5) carrying the real, unmirrored boards, so each port is 0.64 mm from
//! the assessed position along its board, and each station is on the
//! controller port it is really plugged into (1->2B ... 8->3A). +Z is up (ports face up;
//! sources are expected in z > 0). Azimuth is measured from +X toward +Y
//! (counter-clockwise seen from above), elevation above the XY plane, as in
//! `analysis/narrowband-array`.

use crate::linalg::{orth_complement, Mat};
use pacal_proto::{CHANNELS, PORT_LABELS};
use serde::{Deserialize, Serialize};

/// Nominal coordinates bundled with the build: copy of the v9 long-05
/// `as-built-microphone-coordinates.csv` (real board handedness, real port labels).
pub const NOMINAL_CSV: &str = include_str!("../../data/nominal-microphone-coordinates-long-05.csv");

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Mic {
    /// Stream channel index (0..8, port order 1A..4B).
    pub channel: usize,
    pub port: String,
    pub station: u32,
    /// Nominal acoustic-port position, mm.
    pub pos_mm: [f64; 3],
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Geometry {
    /// Indexed by stream channel.
    pub mics: Vec<Mic>,
}

impl Geometry {
    pub fn nominal() -> Self {
        Self::from_csv(NOMINAL_CSV).expect("bundled nominal geometry parses")
    }

    /// Parse the fixture CSV (`station,controller_port,port_x_mm,port_y_mm,port_z_mm,...`).
    pub fn from_csv(text: &str) -> Result<Self, String> {
        let mut lines = text.lines().filter(|l| !l.trim().is_empty());
        let header: Vec<&str> = lines.next().ok_or("empty csv")?.split(',').map(str::trim).collect();
        let col = |name: &str| header.iter().position(|h| *h == name).ok_or(format!("missing column {name}"));
        let (cs, cp, cx, cy, cz) = (col("station")?, col("controller_port")?, col("port_x_mm")?, col("port_y_mm")?, col("port_z_mm")?);
        let mut mics: Vec<Option<Mic>> = vec![None; CHANNELS];
        for l in lines {
            let f: Vec<&str> = l.split(',').map(str::trim).collect();
            let port = f.get(cp).ok_or("short row")?.to_string();
            let channel = PORT_LABELS.iter().position(|p| *p == port).ok_or(format!("unknown port {port}"))?;
            let num = |i: usize| -> Result<f64, String> { f.get(i).ok_or("short row")?.parse::<f64>().map_err(|e| e.to_string()) };
            let m = Mic {
                channel,
                port,
                station: f.get(cs).ok_or("short row")?.parse().map_err(|e: std::num::ParseIntError| e.to_string())?,
                pos_mm: [num(cx)?, num(cy)?, num(cz)?],
            };
            if mics[channel].is_some() {
                return Err(format!("port {} listed twice", m.port));
            }
            mics[channel] = Some(m);
        }
        let mics: Option<Vec<Mic>> = mics.into_iter().collect();
        Ok(Self { mics: mics.ok_or("csv must list all 8 ports")? })
    }

    pub fn positions(&self) -> Vec<[f64; 3]> {
        self.mics.iter().map(|m| m.pos_mm).collect()
    }

    pub fn centroid(&self) -> [f64; 3] {
        let mut c = [0.0; 3];
        for m in &self.mics {
            for k in 0..3 {
                c[k] += m.pos_mm[k] / self.mics.len() as f64;
            }
        }
        c
    }

    /// Largest pairwise separation, mm.
    pub fn aperture_mm(&self) -> f64 {
        let p = self.positions();
        let mut d: f64 = 0.0;
        for i in 0..p.len() {
            for j in i + 1..p.len() {
                d = d.max(dist(p[i], p[j]));
            }
        }
        d
    }
}

/// Speed of sound in dry air, mm/us, at `temp_c` degrees Celsius.
pub fn sound_speed_mm_per_us(temp_c: f64) -> f64 {
    331.3 * (1.0 + temp_c / 273.15).sqrt() / 1000.0
}

pub fn dist(a: [f64; 3], b: [f64; 3]) -> f64 {
    ((a[0] - b[0]).powi(2) + (a[1] - b[1]).powi(2) + (a[2] - b[2]).powi(2)).sqrt()
}

/// Unit vector for azimuth/elevation in degrees.
pub fn unit_from_az_el(az_deg: f64, el_deg: f64) -> [f64; 3] {
    let (az, el) = (az_deg.to_radians(), el_deg.to_radians());
    [el.cos() * az.cos(), el.cos() * az.sin(), el.sin()]
}

/// Azimuth (0..360) and elevation in degrees of a vector.
pub fn az_el_of(v: [f64; 3]) -> (f64, f64) {
    let h = (v[0] * v[0] + v[1] * v[1]).sqrt();
    let az = v[1].atan2(v[0]).to_degrees().rem_euclid(360.0);
    let el = v[2].atan2(h).to_degrees();
    (az, el)
}

pub fn angle_between_deg(a: [f64; 3], b: [f64; 3]) -> f64 {
    let na = dist(a, [0.0; 3]);
    let nb = dist(b, [0.0; 3]);
    let c = ((a[0] * b[0] + a[1] * b[1] + a[2] * b[2]) / (na * nb)).clamp(-1.0, 1.0);
    c.acos().to_degrees()
}

/// The solver's gauge: the 6 rigid-motion modes of the nominal array are
/// removed from the position corrections and the mean delay is zero.
///
/// `pos_basis` (24 x 18) spans corrections with no net translation and no net
/// (linearised) rotation about the nominal centroid, so the calibrated array is
/// expressed in the CAD frame, best-fit to nominal. `delay_basis` (8 x 7) spans
/// zero-mean delays. Both are orthonormal.
#[derive(Clone, Debug)]
pub struct Gauge {
    pub pos_basis: Mat,
    pub delay_basis: Mat,
}

impl Gauge {
    pub fn new(geom: &Geometry) -> Self {
        let n = geom.mics.len();
        let c = geom.centroid();
        let mut g = Mat::zeros(3 * n, 6);
        for (i, m) in geom.mics.iter().enumerate() {
            let r = [m.pos_mm[0] - c[0], m.pos_mm[1] - c[1], m.pos_mm[2] - c[2]];
            for k in 0..3 {
                g[(3 * i + k, k)] = 1.0; // translations
            }
            // Rotation about axis e_k: delta = e_k x r.
            // e_x x r = (0, -r_z, r_y); e_y x r = (r_z, 0, -r_x); e_z x r = (-r_y, r_x, 0)
            g[(3 * i + 1, 3)] = -r[2];
            g[(3 * i + 2, 3)] = r[1];
            g[(3 * i, 4)] = r[2];
            g[(3 * i + 2, 4)] = -r[0];
            g[(3 * i, 5)] = -r[1];
            g[(3 * i + 1, 5)] = r[0];
        }
        let pos_basis = orth_complement(&g);
        let mut ones = Mat::zeros(n, 1);
        for i in 0..n {
            ones[(i, 0)] = 1.0;
        }
        let delay_basis = orth_complement(&ones);
        Self { pos_basis, delay_basis }
    }

    /// Project an arbitrary position perturbation (per mic, mm) onto the gauge:
    /// what the solver can observe. Used to compare against simulated truth.
    pub fn project_positions(&self, delta: &[[f64; 3]]) -> Vec<[f64; 3]> {
        let v: Vec<f64> = delta.iter().flat_map(|d| d.iter().copied()).collect();
        let p = self.pos_basis.transpose().mul_vec(&v);
        let back = self.pos_basis.mul_vec(&p);
        back.chunks(3).map(|c| [c[0], c[1], c[2]]).collect()
    }

    pub fn project_delays(&self, d: &[f64]) -> Vec<f64> {
        let mean = d.iter().sum::<f64>() / d.len() as f64;
        d.iter().map(|x| x - mean).collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn nominal_geometry_matches_fixture() {
        let g = Geometry::nominal();
        assert_eq!(g.mics.len(), 8);
        // Real controller labels (2026-12-01): port 1A is station 4, 4B is station 5,
        // 2B is station 1 (it was "4B" on the mirrored controller CAD).
        assert_eq!(g.mics[0].port, "1A");
        assert_eq!(g.mics[0].station, 4);
        assert_eq!(g.mics[7].port, "4B");
        assert_eq!(g.mics[7].station, 5);
        assert_eq!(g.mics[3].port, "2B");
        assert_eq!(g.mics[3].station, 1);
        let ap = g.aperture_mm();
        assert!(ap > 120.0 && ap < 170.0, "aperture {ap}");
        let zs: Vec<f64> = g.mics.iter().map(|m| m.pos_mm[2]).collect();
        assert!(zs.iter().all(|z| z.abs() < 0.01 || (z - 32.0).abs() < 0.02));
    }

    #[test]
    fn bundled_csv_matches_repo_fixtures() {
        // The bundled copy must equal the v9 builder's as-built output it was copied from.
        let here = env!("CARGO_MANIFEST_DIR");
        let out = format!("{here}/../../mechanical/optimized-fixtures-v9/variants/long-05/output");
        let nominal = Geometry::nominal();
        if let Ok(text) = std::fs::read_to_string(format!("{out}/as-built-microphone-coordinates.csv")) {
            assert_eq!(Geometry::from_csv(&text).unwrap(), nominal);
        }
        // The v9 design CSV (real ports on the assessed positions, for future prints) has the
        // same station -> port plan, and every as-built port is the 0.64 mm mirror shift from it.
        if let Ok(text) = std::fs::read_to_string(format!("{out}/nominal-microphone-coordinates.csv")) {
            let design = Geometry::from_csv(&text).unwrap();
            for (a, d) in nominal.mics.iter().zip(&design.mics) {
                assert_eq!((a.port.as_str(), a.station), (d.port.as_str(), d.station));
                let off = dist(a.pos_mm, d.pos_mm);
                assert!((off - 0.64).abs() < 1e-6, "station {} offset {off}", a.station);
                assert!((a.pos_mm[2] - d.pos_mm[2]).abs() < 1e-9);
            }
        }
        // v8 used the mirrored labels: the same physical jack, relabelled 1A<->3A, 1B<->3B, 2A<->4A, 2B<->4B.
        let v8 = format!("{here}/../../mechanical/optimized-fixtures-v8/variants/long-05/output/nominal-microphone-coordinates.csv");
        if let Ok(text) = std::fs::read_to_string(&v8) {
            let old = Geometry::from_csv(&text).unwrap();
            let swap = |p: &str| -> String {
                let n = match &p[..1] { "1" => "3", "2" => "4", "3" => "1", _ => "2" };
                format!("{n}{}", &p[1..])
            };
            for m in &old.mics {
                let a = nominal.mics.iter().find(|a| a.station == m.station).unwrap();
                assert_eq!(a.port, swap(&m.port), "station {}", m.station);
                assert!((dist(a.pos_mm, m.pos_mm) - 0.64).abs() < 1e-6);
            }
        }
    }

    #[test]
    fn gauge_removes_rigid_motion() {
        let g = Geometry::nominal();
        let gauge = Gauge::new(&g);
        assert_eq!(gauge.pos_basis.n, 24);
        assert_eq!(gauge.pos_basis.m, 18);
        assert_eq!(gauge.delay_basis.m, 7);
        // A pure translation + small rotation projects to ~zero.
        let c = g.centroid();
        let w = [0.002, -0.001, 0.003];
        let delta: Vec<[f64; 3]> = g
            .mics
            .iter()
            .map(|m| {
                let r = [m.pos_mm[0] - c[0], m.pos_mm[1] - c[1], m.pos_mm[2] - c[2]];
                let cr = [w[1] * r[2] - w[2] * r[1], w[2] * r[0] - w[0] * r[2], w[0] * r[1] - w[1] * r[0]];
                [1.5 + cr[0], -0.7 + cr[1], 0.4 + cr[2]]
            })
            .collect();
        let p = gauge.project_positions(&delta);
        for d in p {
            for k in 0..3 {
                assert!(d[k].abs() < 1e-9);
            }
        }
    }

    #[test]
    fn az_el_roundtrip() {
        for (az, el) in [(0.0, 10.0), (135.0, 45.0), (300.0, 80.0)] {
            let (a, e) = az_el_of(unit_from_az_el(az, el));
            assert!((a - az).abs() < 1e-9 && (e - el).abs() < 1e-9);
        }
        assert!((sound_speed_mm_per_us(20.0) - 0.34321).abs() < 1e-4);
    }
}
