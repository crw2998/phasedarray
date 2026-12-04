//! The phone (`web/app.js`) and the server must synthesise the same calls:
//! the server's matched filter is the call the phone plays. This test cuts
//! app.js's call section (from `const NOISE_TONES` to `function callBuffer`),
//! evaluates `makeCall` / `callSample` under node for every call in the app,
//! and compares with `CallSpec::preset` / `CallSpec::sample` sample by
//! sample. Skipped (with a note) if node is not installed.
//!
//! The dataset screen plays calls the server draws at random (thrush
//! whistles at a random mean pitch, warblers with random FM cycles and start
//! phase: `pacal_core::dataset::Generator`); the phone receives their
//! `CallSpec` and synthesises them with the same `callSample`. The second
//! test draws such calls and compares them the same way.

use pacal_core::dataset::Generator;
use pacal_core::signals::{CallSpec, Mulberry32};
use std::process::Command;

const NAMES: [&str; 14] = ["chirp", "wide", "low", "noise", "chirp90", "chirp150", "noise90", "noise150", "motion60", "motion90", "motion150", "bird", "sibilant", "thrush"];

#[test]
fn app_js_synth_matches_signals_rs() {
    if Command::new("node").arg("--version").output().is_err() {
        eprintln!("node not installed: web parity not checked");
        return;
    }
    let app = std::fs::read_to_string(concat!(env!("CARGO_MANIFEST_DIR"), "/../web/app.js")).unwrap();
    let a = app.find("const NOISE_TONES").expect("call section start");
    let b = app.find("function callBuffer").expect("call section end");
    let calls = &app[a..b];
    let fs = [24_000.0, 44_100.0];
    let script = format!(
        "{calls}\nconst out = {{}};\nfor (const name of {names:?}) {{\n  const spec = makeCall(name);\n  if (spec.kind === 'noise') spec.seed = 12345;\n  const tones = spec.kind === 'noise' ? noiseTones(spec) : [];\n  out[name] = {{ spec, v: {fs:?}.map((fs) => {{ const n = Math.ceil(spec.dur * fs) + 1; const v = []; for (let i = 0; i < n; i++) v.push(callSample(spec, i / fs, tones)); return v; }}) }};\n}}\nprocess.stdout.write(JSON.stringify(out));\n",
        names = NAMES,
    );
    let dir = std::env::temp_dir().join(format!("pacal-web-parity-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let path = dir.join("parity.js");
    std::fs::write(&path, script).unwrap();
    let out = Command::new("node").arg(&path).output().expect("node runs");
    let _ = std::fs::remove_dir_all(&dir);
    assert!(out.status.success(), "node: {}", String::from_utf8_lossy(&out.stderr));
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).unwrap();
    for name in NAMES {
        let js = &v[name];
        let spec: CallSpec = serde_json::from_value(js["spec"].clone()).unwrap_or_else(|e| panic!("{name}: {e}"));
        let mut want = CallSpec::preset(name).unwrap();
        if let CallSpec::Noise { seed, .. } = &mut want {
            *seed = 12345;
        }
        assert_eq!(spec, want, "{name}: app.js makeCall and CallSpec::preset differ");
        let tones = match spec {
            CallSpec::Noise { f0, f1, seed, .. } => CallSpec::noise_tones(f0, f1, seed),
            _ => Vec::new(),
        };
        for (k, &f) in fs.iter().enumerate() {
            let samples = js["v"][k].as_array().unwrap();
            assert_eq!(samples.len(), (spec.duration() * f).ceil() as usize + 1, "{name}");
            let mut worst: f64 = 0.0;
            for (i, s) in samples.iter().enumerate() {
                let r = spec.sample(i as f64 / f, &tones);
                worst = worst.max((r - s.as_f64().unwrap()).abs());
            }
            assert!(worst < 1e-9, "{name} at {f} Hz: max difference {worst:e}");
        }
    }
}

/// Run `callSample` under node for explicit specs at the given rates.
fn js_samples(specs: &[CallSpec], fs: &[f64]) -> Option<serde_json::Value> {
    if Command::new("node").arg("--version").output().is_err() {
        eprintln!("node not installed: web parity not checked");
        return None;
    }
    let app = std::fs::read_to_string(concat!(env!("CARGO_MANIFEST_DIR"), "/../web/app.js")).unwrap();
    let a = app.find("const NOISE_TONES").expect("call section start");
    let b = app.find("function callBuffer").expect("call section end");
    let specs_json = serde_json::to_string(specs).unwrap();
    let script = format!(
        "{calls}\nconst specs = {specs_json};\nconst out = specs.map((spec) => {fs:?}.map((fs) => {{ const n = Math.ceil(spec.dur * fs) + 1; const v = []; for (let i = 0; i < n; i++) v.push(callSample(spec, i / fs, [])); return v; }}));\nprocess.stdout.write(JSON.stringify(out));\n",
        calls = &app[a..b],
    );
    let dir = std::env::temp_dir().join(format!("pacal-web-parity-gen-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let path = dir.join("parity.js");
    std::fs::write(&path, script).unwrap();
    let out = Command::new("node").arg(&path).output().expect("node runs");
    let _ = std::fs::remove_dir_all(&dir);
    assert!(out.status.success(), "node: {}", String::from_utf8_lossy(&out.stderr));
    Some(serde_json::from_slice(&out.stdout).unwrap())
}

#[test]
fn app_js_synth_matches_randomized_dataset_calls() {
    let mut specs = Vec::new();
    for kind in ["thrush", "warbler"] {
        let g = Generator::default_for(kind).unwrap();
        for seed in [1u32, 77, 4_000_000_000, 123_456] {
            let mut rng = Mulberry32(seed);
            specs.push(g.draw(&mut rng));
        }
    }
    // The extremes of the ranges too: 3 and 50 FM cycles, the window's edges.
    specs.push(CallSpec::Warbler { fc: 5250.0, dev: 750.0, cycles: 3.0, dur: 0.075, phase: 6.2 });
    specs.push(CallSpec::Warbler { fc: 6750.0, dev: 750.0, cycles: 50.0, dur: 0.075, phase: 0.3 });
    specs.push(CallSpec::Whistle { f0: 1250.0, f1: 2750.0, dur: 0.25, harmonic: 0.1 });
    specs.push(CallSpec::Whistle { f0: 2750.0, f1: 4250.0, dur: 0.25, harmonic: 0.1 });
    let fs = [24_000.0, 48_000.0];
    let Some(v) = js_samples(&specs, &fs) else { return };
    for (s, spec) in specs.iter().enumerate() {
        spec.validate().unwrap_or_else(|e| panic!("{spec:?}: {e}"));
        for (k, &f) in fs.iter().enumerate() {
            let samples = v[s][k].as_array().unwrap();
            assert_eq!(samples.len(), (spec.duration() * f).ceil() as usize + 1);
            let mut worst: f64 = 0.0;
            for (i, x) in samples.iter().enumerate() {
                worst = worst.max((spec.sample(i as f64 / f, &[]) - x.as_f64().unwrap()).abs());
            }
            assert!(worst < 1e-9, "{spec:?} at {f} Hz: max difference {worst:e}");
        }
    }
}
