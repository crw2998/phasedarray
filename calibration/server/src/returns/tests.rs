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

/// The Motion view through the server: a 3-sweep call sent as a still
/// probe, re-analysed at another fraction (`probe_motion`, no new chirp),
/// counted in the bias store, and subtracted from the next probe's estimate;
/// `probe_still` and `probe_motion_bias_clear` update the store.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn motion_probe_reanalysis_and_bias() {
    let dir = std::env::temp_dir().join(format!("pacal-motion-test-{}", crate::auth::random_token(4)));
    let (st, _rx) = State::new(dir.clone());
    let shared: Shared = Arc::new(Mutex::new(st));
    let probes = new_store();
    tokio::spawn(probe_loop(shared.clone(), probes.clone()));
    let mut scene = Scene::new(Truth::zero());
    scene.room.table_z_mm = None;
    scene.room.wall_x_mm = None;
    let call = CallSpec::preset("motion90").unwrap();
    let t0 = now_us() - 6e6;
    let mut emu = DeviceEmu::new(5, t0, 0.0, 9);
    let mut planner = FftPlanner::new();
    let emits = [t0 + 1.2e6, t0 + 2.4e6];
    let srcs = [scene.source_at(60.0, 35.0, 1000.0), scene.source_at(64.0, 37.0, 1000.0)];
    let rendered: Vec<_> = emits.iter().zip(&srcs).map(|(&e, &s)| render_call(&mut planner, &scene, &call, s, emu.input_at(e))).collect();
    let (tx, mut rx) = tokio::sync::mpsc::unbounded_channel::<String>();
    // First probe: still, default fraction; second: f = 0.3333 (snapped to 1/3).
    for (k, &e) in emits.iter().enumerate() {
        let m = serde_json::json!({"t": "probe", "id": 100 + k, "server_us": e, "call": call, "temp_c": 21.0, "still": k == 0, "motion_fraction": if k == 0 { serde_json::Value::Null } else { serde_json::json!(0.3333) }}).to_string();
        assert!(ws_message(&probes, &shared, &m, &tx).unwrap().unwrap().contains("probe_ack"));
    }
    let mut rng = Rng(3);
    let refs: Vec<&_> = rendered.iter().collect();
    for k in 0..35 {
        let frames = mix(k * 4800, 4800, &refs, scene.noise_lsb, &mut rng);
        let pkts = emu.feed(&frames);
        let parsed: Vec<_> = pkts.iter().map(|b| (pacal_proto::packet::parse(b).unwrap().0, b.as_slice())).collect();
        shared.lock().unwrap().ingest("test", &parsed);
    }
    async fn next(rx: &mut tokio::sync::mpsc::UnboundedReceiver<String>) -> serde_json::Value {
        let r = tokio::time::timeout(std::time::Duration::from_secs(30), rx.recv()).await.expect("reply in time").unwrap();
        serde_json::from_str::<serde_json::Value>(&r).unwrap()
    }
    let mut results = std::collections::HashMap::new();
    while results.len() < 2 {
        let v = next(&mut rx).await;
        assert_eq!(v["t"], "probe_result", "{v}");
        results.insert(v["id"].as_u64().unwrap(), v);
    }
    let (a, b) = (&results[&100], &results[&101]);
    for v in [a, b] {
        assert_eq!(v["accepted"], true, "{:?}", v["reject"]);
        let m = &v["motion"];
        assert!(m.is_object(), "motion error {:?}", v["motion_error"]);
        assert!((v["motion_fraction"].as_f64().unwrap() - 1.0 / 3.0).abs() < 1e-12);
        assert_eq!(m["same_spectrum"], true);
        // A still source: no significant motion, a small sigma at this SNR.
        assert!(m["raw"]["sigma_deg"].as_f64().unwrap() < 0.2 && m["raw"]["angle_deg"].as_f64().unwrap() < 0.3, "{}", m["raw"]);
    }
    assert_eq!(a["still"], true);
    assert!(a["motion"]["bias"].is_null(), "the first still probe has no other still probe to subtract");
    assert_eq!(a["motion_bias"]["n"], 1);
    // The second probe gets the first one's difference subtracted (n = 1, from all directions: fewer than 3 near).
    assert_eq!(b["motion"]["bias"]["n"], 1);
    let (raw, cor, bias) = (&b["motion"]["raw"]["d_deg"], &b["motion"]["delta"]["d_deg"], &b["motion"]["bias"]["d_deg"]);
    for i in 0..2 {
        assert!((raw[i].as_f64().unwrap() - bias[i].as_f64().unwrap() - cor[i].as_f64().unwrap()).abs() < 1e-9);
    }
    assert!((bias[0].as_f64().unwrap() - a["motion"]["raw"]["d_deg"][0].as_f64().unwrap()).abs() < 1e-9);
    // Re-analysis at another fraction without chirping: the probe from memory;
    // the still probe's sample at that fraction is computed for the bias.
    let m = serde_json::json!({"t": "probe_motion", "id": 101, "fraction": 0.2}).to_string();
    assert!(ws_message(&probes, &shared, &m, &tx).unwrap().is_none());
    let v = next(&mut rx).await;
    assert_eq!(v["t"], "probe_motion", "{v}");
    assert!((v["fraction"].as_f64().unwrap() - 0.2).abs() < 1e-12);
    assert!((v["motion"]["fraction"].as_f64().unwrap() - 0.2).abs() < 1e-12);
    assert_eq!(v["motion"]["same_spectrum"], false, "0.2 is not a sweep boundary");
    assert!(v["motion"]["note"].as_str().unwrap().contains("sweep boundary"));
    assert_eq!(v["motion_bias"]["n"], 1);
    assert_eq!(v["motion"]["bias"]["n"], 1);
    // Mark the second probe still too; summaries per fraction.
    let m = serde_json::json!({"t": "probe_still", "id": 101, "still": true}).to_string();
    let r: serde_json::Value = serde_json::from_str(&ws_message(&probes, &shared, &m, &tx).unwrap().unwrap()).unwrap();
    assert_eq!(r["t"], "probe_motion_bias");
    assert_eq!(r["total"], 2);
    assert_eq!(r["groups"][0]["n"], 2, "{r}");
    let v = next(&mut rx).await;
    assert_eq!(v["t"], "probe_motion");
    assert_eq!(v["still"], true);
    let all: serde_json::Value = serde_json::from_str(&ws_message(&probes, &shared, r#"{"t":"probe_motion_bias"}"#, &tx).unwrap().unwrap()).unwrap();
    assert_eq!(all["groups"].as_array().unwrap().len(), 2, "fractions 1/3 and 0.2: {all}");
    // The store is persisted (writer thread).
    let path = dir.join(crate::motion_bias::FILE);
    for _ in 0..50 {
        if std::fs::read(&path).ok().and_then(|b| serde_json::from_slice::<crate::motion_bias::BiasStore>(&b).ok()).is_some_and(|s| s.entries.len() == 2) {
            break;
        }
        tokio::time::sleep(std::time::Duration::from_millis(100)).await;
    }
    assert_eq!(crate::motion_bias::BiasStore::load(&dir).entries.len(), 2);
    let r = ws_message(&probes, &shared, &serde_json::json!({"t": "probe_motion_bias_clear", "call": call}).to_string(), &tx).unwrap().unwrap();
    assert!(r.contains("\"total\":0"), "{r}");
    tokio::time::sleep(std::time::Duration::from_millis(300)).await;
    let _ = std::fs::remove_dir_all(&dir);
}
