//! Stationary-bias calibration of the Returns mode's motion analysis.
//!
//! A probe sent with `still: true` ("this chirp: holding still") is a
//! stationary sample: its early -> late direction difference is what the
//! frequency-dependent effects and the noise alone produce for that call
//! type, fraction and direction. The store keeps each still probe's raw
//! difference per fraction (`pacal_core::motion::BiasSample`), grouped by the
//! call's signature (the call up to its noise seed). A probe's motion
//! estimate gets the mean of the other still probes of the same call type
//! and fraction subtracted (`pacal_core::motion::bias_from`: those within
//! 25 deg of its direction if there are at least 3, else all), with the
//! mean's uncertainty added to its covariance.
//!
//! Persisted as `data_dir/motion-bias.json` (written by the writer thread);
//! a still probe whose sample at a new fraction is missing is recomputed
//! from its raw window (memory, else `data_dir/probes/<id>`).

use pacal_core::motion::{self, BiasSample};
use pacal_core::signals::CallSpec;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};

pub const FILE: &str = "motion-bias.json";

/// Fraction key of the store (4 decimals: 1/3 -> "0.3333").
pub fn key(f: f64) -> String {
    format!("{f:.4}")
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct BiasEntry {
    pub id: u64,
    pub signature: String,
    pub label: String,
    pub call: CallSpec,
    /// Full call's direction, deg.
    pub az_deg: f64,
    pub el_deg: f64,
    /// Raw difference per fraction key.
    pub samples: BTreeMap<String, BiasSample>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct BiasStore {
    pub entries: Vec<BiasEntry>,
}

/// What the phone shows of one call type x fraction.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct BiasSummary {
    pub label: String,
    pub signature: String,
    pub fraction: f64,
    pub n: usize,
    /// Mean early -> late difference [d_az cos el, d_el], deg; std per axis; |mean| and its standard error.
    pub d_deg: [f64; 2],
    pub scatter_deg: [f64; 2],
    pub angle_deg: f64,
    pub se_deg: f64,
}

impl BiasStore {
    pub fn path(data_dir: &Path) -> PathBuf {
        data_dir.join(FILE)
    }

    pub fn load(data_dir: &Path) -> Self {
        std::fs::read(Self::path(data_dir)).ok().and_then(|b| serde_json::from_slice(&b).ok()).unwrap_or_default()
    }

    pub fn to_bytes(&self) -> Vec<u8> {
        serde_json::to_vec_pretty(self).unwrap_or_default()
    }

    pub fn is_still(&self, id: u64) -> bool {
        self.entries.iter().any(|e| e.id == id)
    }

    /// Add (or update) a still probe's raw sample at fraction `f`.
    pub fn add(&mut self, id: u64, call: &CallSpec, az_deg: f64, el_deg: f64, f: f64, s: BiasSample) {
        let sig = call.signature();
        match self.entries.iter_mut().find(|e| e.id == id) {
            Some(e) => {
                e.samples.insert(key(f), s);
            }
            None => {
                let mut samples = BTreeMap::new();
                samples.insert(key(f), s);
                self.entries.push(BiasEntry { id, signature: sig, label: call.label(), call: call.clone(), az_deg, el_deg, samples });
            }
        }
    }

    /// Register a still probe without a sample yet (filled in on demand).
    pub fn mark(&mut self, id: u64, call: &CallSpec, az_deg: f64, el_deg: f64) {
        if !self.is_still(id) {
            self.entries.push(BiasEntry { id, signature: call.signature(), label: call.label(), call: call.clone(), az_deg, el_deg, samples: BTreeMap::new() });
        }
    }

    pub fn remove(&mut self, id: u64) {
        self.entries.retain(|e| e.id != id);
    }

    /// Remove all entries, or those of one call type.
    pub fn clear(&mut self, call: Option<&CallSpec>) {
        match call {
            Some(c) => {
                let sig = c.signature();
                self.entries.retain(|e| e.signature != sig);
            }
            None => self.entries.clear(),
        }
    }

    /// Still probes of this call type lacking a sample at `f`.
    pub fn missing(&self, signature: &str, f: f64) -> Vec<u64> {
        let k = key(f);
        self.entries.iter().filter(|e| e.signature == signature && !e.samples.contains_key(&k)).map(|e| e.id).collect()
    }

    /// The samples of this call type at `f`, without probe `exclude`.
    pub fn samples(&self, signature: &str, f: f64, exclude: Option<u64>) -> Vec<BiasSample> {
        let k = key(f);
        self.entries.iter().filter(|e| e.signature == signature && Some(e.id) != exclude).filter_map(|e| e.samples.get(&k).cloned()).collect()
    }

    pub fn summary(&self, signature: &str, f: f64) -> Option<BiasSummary> {
        let s = self.samples(signature, f, None);
        let label = self.entries.iter().find(|e| e.signature == signature)?.label.clone();
        summarize(label, signature.to_string(), f, &s)
    }

    /// One summary per call type x fraction with samples.
    pub fn groups(&self) -> Vec<BiasSummary> {
        let mut keys: Vec<(String, String)> = Vec::new();
        for e in &self.entries {
            for k in e.samples.keys() {
                if !keys.iter().any(|x| x.0 == e.signature && &x.1 == k) {
                    keys.push((e.signature.clone(), k.clone()));
                }
            }
        }
        keys.iter().filter_map(|(sig, k)| self.summary(sig, k.parse().unwrap_or(motion::DEFAULT_FRACTION))).collect()
    }
}

fn summarize(label: String, signature: String, f: f64, s: &[BiasSample]) -> Option<BiasSummary> {
    if s.is_empty() {
        return None;
    }
    let n = s.len() as f64;
    let m = [s.iter().map(|x| x.d_deg[0]).sum::<f64>() / n, s.iter().map(|x| x.d_deg[1]).sum::<f64>() / n];
    let sd = |i: usize| (s.iter().map(|x| (x.d_deg[i] - m[i]).powi(2)).sum::<f64>() / (n - 1.0).max(1.0)).sqrt();
    let scatter = [sd(0), sd(1)];
    let angle = m[0].hypot(m[1]);
    let se = if angle > 0.0 {
        let u = [m[0] / angle, m[1] / angle];
        ((u[0] * scatter[0]).powi(2) + (u[1] * scatter[1]).powi(2)).sqrt() / n.sqrt()
    } else {
        (0.5 * (scatter[0].powi(2) + scatter[1].powi(2))).sqrt() / n.sqrt()
    };
    Some(BiasSummary { label, signature, fraction: f, n: s.len(), d_deg: m, scatter_deg: scatter, angle_deg: angle, se_deg: se })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn store_groups_and_excludes() {
        let c = CallSpec::preset("motion90").unwrap();
        let n1 = CallSpec::Noise { f0: 2000.0, f1: 10_000.0, dur: 0.06, seed: 1 };
        let n2 = CallSpec::Noise { f0: 2000.0, f1: 10_000.0, dur: 0.06, seed: 2 };
        let s = |d: [f64; 2]| BiasSample { az_deg: 10.0, el_deg: 30.0, d_deg: d, cov_deg2: [[1e-4, 0.0], [0.0, 1e-4]] };
        let mut b = BiasStore::default();
        let f = 1.0 / 3.0;
        b.add(1, &c, 10.0, 30.0, f, s([0.1, 0.0]));
        b.add(2, &c, 12.0, 30.0, f, s([0.3, 0.2]));
        b.add(3, &n1, 12.0, 30.0, f, s([1.0, 1.0]));
        b.add(4, &n2, 12.0, 30.0, f, s([3.0, 3.0]));
        // Noise calls with different seeds are one call type.
        assert_eq!(n1.signature(), n2.signature());
        assert_eq!(b.samples(&n1.signature(), f, None).len(), 2);
        let sm = b.summary(&c.signature(), f).unwrap();
        assert_eq!(sm.n, 2);
        assert!((sm.d_deg[0] - 0.2).abs() < 1e-12 && (sm.d_deg[1] - 0.1).abs() < 1e-12);
        assert_eq!(b.samples(&c.signature(), f, Some(1)).len(), 1);
        assert_eq!(b.groups().len(), 2);
        // Another fraction: both still probes need a sample there.
        assert_eq!(b.missing(&c.signature(), 0.2).len(), 2);
        b.remove(1);
        b.clear(Some(&n1));
        assert_eq!(b.entries.len(), 1);
        let round: BiasStore = serde_json::from_slice(&b.to_bytes()).unwrap();
        assert_eq!(round.entries.len(), 1);
    }
}
