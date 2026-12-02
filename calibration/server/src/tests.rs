//! Server pipeline regression test: simulator packets -> State::ingest,
//! emits -> processing loop (detection, solves) -> stop -> result files.

use crate::state::{processing_loop, State};
use pacal_core::geometry::Gauge;
use pacal_core::signals::CallSpec;
use pacal_sim::device::DeviceEmu;
use pacal_sim::synth::{mix, render_call, Rng, Scene, Truth};
use rustfft::FftPlanner;
use std::sync::{Arc, Mutex};

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn session_end_to_end() {
    let dir = std::env::temp_dir().join(format!("pacal-server-test-{}", crate::auth::random_token(4)));
    let (st, _rx) = State::new(dir.clone());
    let shared = Arc::new(Mutex::new(st));
    let call = CallSpec::default();
    shared.lock().unwrap().start_session("test", 21.0, call.clone(), None, "test").unwrap();
    tokio::spawn(processing_loop(shared.clone()));

    let mut rng = Rng(99);
    let mut truth = Truth::random(&mut rng, 1.0, 5.0, 1.0);
    let probe = Scene::new(Truth::zero());
    truth.delta_mm = Gauge::new(&probe.geom).project_positions(&truth.delta_mm);
    let mut scene = Scene::new(truth.clone());
    scene.room.table_z_mm = Some(-400.0);
    let calls = 24;
    let t0 = crate::state::now_us() - 60e6;
    let mut emu = DeviceEmu::new(7, t0, 25.0, 3);
    let mut planner = FftPlanner::new();
    let mut renders = Vec::new();
    for k in 0..calls {
        let az = (k as f64 * 137.5) % 360.0;
        let el = [12.0, 35.0, 62.0, 80.0][k % 4];
        let src = scene.source_at(az, el, 900.0 + 40.0 * k as f64);
        let emit_us = t0 + (1.5 + 1.6 * k as f64) * 1e6;
        renders.push((k as u64 + 1, emit_us, render_call(&mut planner, &scene, &call, src, emu.input_at(emit_us))));
    }
    let chunk = 4800usize;
    let total_chunks = ((1.5 + 1.6 * calls as f64 + 2.0) * 10.0) as i64;
    for n in 0..total_chunks {
        let c0 = n * chunk as i64;
        let active: Vec<_> = renders.iter().map(|r| &r.2).filter(|r| r.end() > c0 && r.start < c0 + chunk as i64).collect();
        let frames = mix(c0, chunk, &active, scene.noise_lsb, &mut rng);
        let pkts = emu.feed(&frames);
        let parsed: Vec<_> = pkts.iter().map(|b| (pacal_proto::packet::parse(b).unwrap().0, b.as_slice())).collect();
        let end_us = emu.time_of_input((c0 + chunk as i64) as f64);
        let mut st = shared.lock().unwrap();
        st.ingest("test", &parsed);
        for (id, emit_us, _) in &renders {
            if *emit_us <= end_us && *emit_us > end_us - 0.1e6 {
                st.add_emit(*id, emit_us - 30_000.0, None).unwrap();
            }
        }
    }
    // Wait for all detections.
    for _ in 0..300 {
        tokio::time::sleep(std::time::Duration::from_millis(100)).await;
        let st = shared.lock().unwrap();
        if st.session.as_ref().unwrap().detections.len() == calls {
            break;
        }
    }
    {
        let st = shared.lock().unwrap();
        let s = st.session.as_ref().unwrap();
        let ok = s.detections.iter().filter(|d| d.ok).count();
        assert!(ok >= calls - 1, "accepted {ok}/{calls}: {:?}", s.detections.iter().map(|d| d.reject.clone()).collect::<Vec<_>>());
        let lat: Vec<f64> = s.detections.iter().filter_map(|d| d.latency_ms).collect();
        assert!(lat.iter().all(|l| (20.0..60.0).contains(l)), "latencies {lat:?}");
    }
    shared.lock().unwrap().stop_session().unwrap();
    let mut done = false;
    for _ in 0..200 {
        tokio::time::sleep(std::time::Duration::from_millis(100)).await;
        if shared.lock().unwrap().session.as_ref().unwrap().result.is_some() {
            done = true;
            break;
        }
    }
    assert!(done, "no final result");
    let st = shared.lock().unwrap();
    let r = st.session.as_ref().unwrap().result.as_ref().unwrap();
    let mut sq = 0.0;
    for m in &r.solution.mics {
        for k in 0..3 {
            sq += (m.delta_mm[k] - truth.delta_mm[m.channel][k]).powi(2);
        }
    }
    let rms = (sq / 24.0).sqrt();
    assert!(rms < 0.05, "position error rms {rms} mm");
    let sdir = st.session.as_ref().unwrap().dir.clone();
    drop(st);
    // Files are written by the background writer thread.
    for _ in 0..50 {
        if sdir.join("result.csv").exists() {
            break;
        }
        tokio::time::sleep(std::time::Duration::from_millis(100)).await;
    }
    for f in ["meta.json", "events.jsonl", "detections.jsonl", "audio.pac", "result.json", "result.csv"] {
        assert!(sdir.join(f).exists(), "{f} missing");
    }
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn device_air_temperature_and_offset() {
    let dir = std::env::temp_dir().join(format!("pacal-air-test-{}", crate::auth::random_token(4)));
    let (mut st, _rx) = State::new(dir.clone());
    let now = crate::state::now_us();
    // No telemetry yet: no device temperature, offset can't be set.
    assert!(st.air_view(now)["temp_c"].is_null());
    assert!(st.set_room_temp(22.0).is_err());
    st.device.diag.telemetry(now, serde_json::json!({"env": {"temp_c": 25.5, "pressure_pa": 102290.0}})).unwrap();
    let v = st.air_view(now);
    assert_eq!(v["raw_c"], 25.5);
    assert_eq!(v["temp_c"], 25.5);
    assert_eq!(v["calibrated"], false);
    let s = st.set_room_temp(22.0).unwrap();
    assert!((s.temp_offset_c + 3.5).abs() < 1e-9);
    assert_eq!(st.air_view(now)["temp_c"], 22.0);
    // Implausible readings are refused.
    assert!(st.set_room_temp(40.0).is_err());
    // Sessions record the raw reading and the offset.
    let id = st.start_session("t", 22.0, pacal_core::signals::CallSpec::default(), None, "test").unwrap();
    st.set_session_temp_source("device");
    let m = &st.session.as_ref().unwrap().meta;
    assert_eq!(m.id, id);
    assert_eq!(m.device_temp_raw_c, Some(25.5));
    assert_eq!(m.temp_source.as_deref(), Some("device"));
    let _ = std::fs::remove_dir_all(dir);
}
