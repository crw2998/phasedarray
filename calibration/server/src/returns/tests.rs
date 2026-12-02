//! Probe round trip: simulator packets -> State::ingest, a `probe` message ->
//! probe loop -> `probe_result` on that client's channel; no session touched.

use super::*;
use crate::state::State;
use pacal_sim::device::DeviceEmu;
use pacal_sim::synth::{mix, render_call, Plane, Rng, Scene, Truth};
use rustfft::FftPlanner;

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn probe_round_trip() {
    let dir = std::env::temp_dir().join(format!("pacal-probe-test-{}", crate::auth::random_token(4)));
    let (st, _rx) = State::new(dir.clone());
    let shared: Shared = Arc::new(Mutex::new(st));
    let probes = new_store();
    tokio::spawn(probe_loop(shared.clone(), probes.clone()));

    let mut scene = Scene::new(Truth::zero());
    scene.room.table_z_mm = None;
    scene.room.wall_x_mm = None;
    let cen = scene.geom.centroid();
    scene.room.planes.push(Plane::axis(2, cen[2] + 1100.0, 0.5));
    let call = CallSpec::default();
    let src = scene.source_at(100.0, 40.0, 900.0);
    let t0 = now_us() - 5e6;
    let mut emu = DeviceEmu::new(3, t0, 20.0, 4);
    let emit_us = t0 + 1.2e6;
    let mut planner = FftPlanner::new();
    let rendered = render_call(&mut planner, &scene, &call, src, emu.input_at(emit_us));

    // The phone reports the probe (30 ms early, like a real output latency) before the audio arrives.
    let (tx, mut rx) = tokio::sync::mpsc::unbounded_channel::<String>();
    let id = 4242u64;
    let m = serde_json::json!({"t": "probe", "id": id, "server_us": emit_us - 30_000.0, "call": call, "temp_c": 21.0}).to_string();
    let ack = ws_message(&probes, &shared, &m, &tx).expect("ours").expect("ack");
    assert!(ack.contains("\"probe_ack\""), "{ack}");
    // A retry is ignored; other messages are not ours.
    assert!(ws_message(&probes, &shared, &m, &tx).unwrap().is_none());
    assert!(ws_message(&probes, &shared, r#"{"t":"ping","c":1}"#, &tx).is_none());

    let mut rng = Rng(8);
    let mut fed_until = std::time::Instant::now();
    for k in 0..25 {
        let frames = mix(k * 4800, 4800, &[&rendered], scene.noise_lsb, &mut rng);
        let pkts = emu.feed(&frames);
        let parsed: Vec<_> = pkts.iter().map(|b| (pacal_proto::packet::parse(b).unwrap().0, b.as_slice())).collect();
        shared.lock().unwrap().ingest("test", &parsed);
        fed_until = std::time::Instant::now();
    }
    let reply = tokio::time::timeout(std::time::Duration::from_secs(20), rx.recv()).await.expect("result in time").unwrap();
    let wait = fed_until.elapsed();
    let v: serde_json::Value = serde_json::from_str(&reply).unwrap();
    assert_eq!(v["t"], "probe_result", "{}", &reply[..reply.len().min(400)]);
    assert_eq!(v["id"], id);
    assert_eq!(v["accepted"], true, "reject {:?}", v["reject"]);
    assert_eq!(v["geometry"], "nominal (CAD)");
    let lat = v["latency_ms"].as_f64().unwrap();
    assert!((15.0..60.0).contains(&lat), "latency {lat}");
    let az = v["direction"]["az_deg"].as_f64().unwrap();
    assert!((az - 100.0).abs() < 3.0, "az {az}");
    let r = &v["returns"];
    assert_eq!(r["ch"].as_array().unwrap().len(), CHANNELS);
    for ch in r["ch"].as_array().unwrap() {
        assert_eq!(ch["flag"], "ok", "{ch}");
    }
    assert_eq!(r["srp"]["slices"].as_array().unwrap().len(), 7);
    eprintln!("probe result {} bytes, compute {} ms, {} ms after the last audio", reply.len(), v["compute_ms"], wait.as_millis());
    assert!(reply.len() < 130_000);
    assert!(wait.as_secs_f64() < 2.0, "result {} ms after the audio", wait.as_millis());

    // History: list and get.
    let list = ws_message(&probes, &shared, r#"{"t":"probe_list"}"#, &tx).unwrap().unwrap();
    assert!(list.contains(&format!("\"id\":{id}")), "{list}");
    let again = ws_message(&probes, &shared, &format!(r#"{{"t":"probe_get","id":{id}}}"#), &tx).unwrap().unwrap();
    assert_eq!(again, reply);
    // Raw window kept under probes/, and no calibration session was created.
    let base = dir.join("probes").join(id.to_string());
    for _ in 0..50 {
        if base.with_extension("json").exists() && base.with_extension("pcm").exists() {
            break;
        }
        tokio::time::sleep(std::time::Duration::from_millis(100)).await;
    }
    let meta: serde_json::Value = serde_json::from_slice(&std::fs::read(base.with_extension("json")).unwrap()).unwrap();
    let frames = meta["frames"].as_u64().unwrap() as usize;
    assert_eq!(std::fs::metadata(base.with_extension("pcm")).unwrap().len() as usize, frames * CHANNELS * 2);
    assert!(shared.lock().unwrap().session.is_none());
    assert_eq!(std::fs::read_dir(dir.join("sessions")).unwrap().count(), 0);

    // A bad call is refused at once (a probe without audio times out with an
    // error after PROBE_TIMEOUT_S; not waited for here).
    let bad = serde_json::json!({"t": "probe", "id": 7, "server_us": now_us(), "call": {"kind": "chirp", "f0": 2000.0, "f1": 20000.0, "dur": 0.05}}).to_string();
    assert!(ws_message(&probes, &shared, &bad, &tx).unwrap().unwrap().contains("probe_error"));
    // While a calibration run is chirping, probes are refused (its emit windows would
    // hear them) and the run is left alone.
    {
        let mut st = shared.lock().unwrap();
        st.start_session("test", 21.0, CallSpec::default(), None, "test").unwrap();
        st.add_emit(1, now_us(), None).unwrap();
    }
    let p2 = serde_json::json!({"t": "probe", "id": 8, "server_us": now_us(), "call": call}).to_string();
    let r2 = ws_message(&probes, &shared, &p2, &tx).unwrap().unwrap();
    assert!(r2.contains("probe_error") && r2.contains("chirping"), "{r2}");
    assert_eq!(shared.lock().unwrap().session.as_ref().unwrap().emits.len(), 1);
    tokio::time::sleep(std::time::Duration::from_millis(300)).await; // let the writer thread finish
    let _ = std::fs::remove_dir_all(&dir);
}
