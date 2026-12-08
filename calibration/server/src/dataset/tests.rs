//! Dataset capture round trip: a `dataset_plan`, simulator audio of the
//! planned chirp / thrush call / chirp through State::ingest, `dataset_emits`
//! -> the loop labels and writes the sample; no calibration session touched;
//! the archive download; refusal while a calibration run chirps.

use super::*;
use crate::state::State;
use pacal_core::dataset::{load_input, load_labels, Flag};
use pacal_core::geometry::{angle_between_deg, unit_from_az_el};
use pacal_sim::device::DeviceEmu;
use pacal_sim::synth::{mix, render_call, Plane, Rng, Scene, Truth};
use rustfft::FftPlanner;

async fn next(rx: &mut tokio::sync::mpsc::UnboundedReceiver<String>, t: &str) -> serde_json::Value {
    loop {
        let r = tokio::time::timeout(std::time::Duration::from_secs(30), rx.recv()).await.expect("reply in time").unwrap();
        let v: serde_json::Value = serde_json::from_str(&r).unwrap();
        if v["t"] == t || v["t"] == "dataset_error" {
            return v;
        }
    }
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn dataset_capture_round_trip() {
    let dir = std::env::temp_dir().join(format!("pacal-dataset-test-{}", crate::auth::random_token(4)));
    let (st, _rx) = State::new(dir.clone());
    let shared: Shared = Arc::new(Mutex::new(st));
    let hub = new_hub();
    tokio::spawn(dataset_loop(shared.clone(), hub.clone()));
    let (tx, mut rx) = tokio::sync::mpsc::unbounded_channel::<String>();

    // The default datasets exist.
    assert!(ws_message(&hub, r#"{"t":"dataset_list"}"#, &tx).unwrap().is_none());
    let l = next(&mut rx, "dataset_list").await;
    let names: Vec<&str> = l["datasets"].as_array().unwrap().iter().map(|d| d["name"].as_str().unwrap()).collect();
    assert_eq!(names, ["thrush", "warbler"], "{l}");
    assert_eq!(l["datasets"][0]["kind"], "thrush");
    assert_eq!(l["datasets"][1]["generator"]["cycles_dist"], "log_uniform");
    assert!(ws_message(&hub, r#"{"t":"ping","c":1}"#, &tx).is_none(), "not ours");

    // No device audio yet: refused.
    ws_message(&hub, r#"{"t":"dataset_plan","name":"thrush"}"#, &tx);
    let e = next(&mut rx, "dataset_plan").await;
    assert!(e["error"].as_str().unwrap().contains("no device audio"), "{e}");

    // A room with a ceiling and a wall; the device streams.
    let mut scene = Scene::new(Truth::zero());
    scene.room.table_z_mm = None;
    let cen = scene.geom.centroid();
    scene.room.planes.push(Plane::axis(2, cen[2] + 1300.0, 0.5));
    let src = scene.source_at(140.0, 35.0, 1200.0);
    let t0 = now_us() - 8e6;
    let mut emu = DeviceEmu::new(3, t0, 15.0, 4);
    let mut rng = Rng(5);
    let mut fed = 0usize;
    let mut feed = |emu: &mut DeviceEmu, upto_s: f64, calls: &[&pacal_sim::synth::Rendered], rng: &mut Rng| {
        while (fed as f64) < upto_s * 48_000.0 {
            let frames = mix(fed as i64, 4800, calls, scene.noise_lsb, rng);
            fed += 4800;
            let pkts = emu.feed(&frames);
            let parsed: Vec<_> = pkts.iter().map(|b| (pacal_proto::packet::parse(b).unwrap().0, b.as_slice())).collect();
            shared.lock().unwrap().ingest("test", &parsed);
        }
    };
    feed(&mut emu, 1.0, &[], &mut rng);

    // Plan: the server draws the thrush call; chirp, gap, call, gap, chirp.
    ws_message(&hub, r#"{"t":"dataset_plan","name":"thrush","gap_s":1.0}"#, &tx);
    let p = next(&mut rx, "dataset_plan").await;
    assert_eq!(p["t"], "dataset_plan", "{p}");
    let items = p["items"].as_array().unwrap();
    assert_eq!(items.len(), 3);
    assert_eq!(items[1]["call"]["kind"], "whistle");
    assert_eq!(p["queued"], 0);
    // Recording continuously: the phone asks for the next plan while it plays
    // this one, and plays it after a 2.5 s pause to move (another spot).
    ws_message(&hub, r#"{"t":"dataset_plan","name":"thrush","gap_s":1.0}"#, &tx);
    let p2 = next(&mut rx, "dataset_plan").await;
    assert_eq!(p2["t"], "dataset_plan", "{p2}");
    assert_ne!(p2["plan_id"], p["plan_id"]);
    let src2 = scene.source_at(250.0, 20.0, 1500.0);
    let emit0 = t0 + 2.0e6;
    let emit0_2 = emit0 + (p["total_s"].as_f64().unwrap() + 2.5) * 1e6;
    let mut planner = FftPlanner::new();
    let mut rendered = Vec::new();
    let (mut reported, mut reported2) = (Vec::new(), Vec::new());
    for (plan, e0, at, out) in [(&p, emit0, src, &mut reported), (&p2, emit0_2, src2, &mut reported2)] {
        for it in plan["items"].as_array().unwrap() {
            let call: pacal_core::signals::CallSpec = serde_json::from_value(it["call"].clone()).unwrap();
            let e = e0 + it["offset_s"].as_f64().unwrap() * 1e6;
            rendered.push(render_call(&mut planner, &scene, &call, at, emu.input_at(e)));
            // Reported 25 ms early (output latency), like a real phone.
            out.push(e - 25_000.0);
        }
    }
    let m = serde_json::json!({"t": "dataset_emits", "plan_id": p["plan_id"], "emits": reported, "temp_c": 21.0, "temp_source": "manual"}).to_string();
    ws_message(&hub, &m, &tx);
    let ack = next(&mut rx, "dataset_ack").await;
    assert_eq!(ack["t"], "dataset_ack", "{ack}");
    let sample = ack["sample_id"].as_str().unwrap().to_string();
    let m = serde_json::json!({"t": "dataset_emits", "plan_id": p2["plan_id"], "emits": reported2, "temp_c": 21.0, "temp_source": "manual"}).to_string();
    ws_message(&hub, &m, &tx);
    let ack2 = next(&mut rx, "dataset_ack").await;
    assert_eq!(ack2["t"], "dataset_ack", "{ack2}");
    let sample2 = ack2["sample_id"].as_str().unwrap().to_string();
    let refs: Vec<&_> = rendered.iter().collect();
    feed(&mut emu, 2.0 + p["total_s"].as_f64().unwrap() + 2.5 + p2["total_s"].as_f64().unwrap() + 1.2, &refs, &mut rng);
    let r = next(&mut rx, "dataset_result").await;
    assert_eq!(r["t"], "dataset_result", "{r}");
    let s = &r["sample"];
    assert_eq!(s["sample_id"], sample.as_str());
    assert_eq!(s["flag"], "ok", "{s}");
    assert_eq!(r["counts"]["total"], 1);
    let r2 = next(&mut rx, "dataset_result").await;
    assert_eq!(r2["t"], "dataset_result", "{r2}");
    assert_eq!((r2["sample"]["sample_id"].as_str(), r2["sample"]["flag"].as_str(), r2["counts"]["total"].as_u64()), (Some(sample2.as_str()), Some("ok"), Some(2)), "{r2}");
    let err2 = angle_between_deg(unit_from_az_el(r2["sample"]["az_deg"].as_f64().unwrap(), r2["sample"]["el_deg"].as_f64().unwrap()), unit_from_az_el(250.0, 20.0));
    assert!(err2 < 2.0, "second label {err2} deg off");
    let err = angle_between_deg(unit_from_az_el(s["az_deg"].as_f64().unwrap(), s["el_deg"].as_f64().unwrap()), unit_from_az_el(140.0, 35.0));
    assert!(err < 2.0, "label {err} deg off");
    assert!(s["agreement_deg"].as_f64().unwrap() < 0.5, "{}", s["agreement_deg"]);
    eprintln!("label {:.2} deg off, chirps agree to {:.3} deg, compute {} ms", err, s["agreement_deg"], r["compute_ms"]);

    // On disk (DATASET.md): labels separate from the model input.
    let ddir = dir.join("datasets").join("thrush");
    let sdir = ddir.join("samples").join(&sample);
    let labels = load_labels(&sdir).unwrap();
    assert_eq!(labels.calls.len(), 1);
    assert_eq!(labels.refs.len(), 2);
    assert!(labels.refs.iter().all(|r| r.accepted && r.source_mm.is_some()));
    assert_eq!(labels.label.flag, Flag::Ok);
    assert!(labels.label.source_mm.is_some());
    let c = &labels.calls[0];
    assert_eq!(c.spec["seed"].as_u64().unwrap(), p["seed"].as_u64().unwrap());
    assert_eq!(c.spec["kind"], "whistle");
    assert!((2000.0..=3500.0).contains(&c.spec["mean_hz"].as_f64().unwrap()));
    assert!(labels.versions.server.starts_with("pacal-server") && labels.versions.calibration == "nominal" && labels.versions.firmware.is_none());
    // The detected chirps put the call's arrival ~25 ms (reported early) + flight after its reported emission.
    let lat = (c.arrival_frame - c.emit_frame) / 24.0;
    assert!((20.0..40.0).contains(&lat), "arrival - emit {lat} ms");
    let input = load_input(&sdir).unwrap();
    assert_eq!((input.fs, input.channels, input.temp_source.as_str(), input.temp_c), (24_000, 8, "manual", Some(21.0)));
    assert_eq!(input.channel_ports, ["1A", "1B", "2A", "2B", "3A", "3B", "4A", "4B"]);
    assert_eq!(input.geometry.source, "nominal");
    assert!(input.start_unix_us.is_some());
    assert_eq!(input.calls.len(), 1);
    let w = input.calls[0].window;
    let dur = 0.25 * 24_000.0;
    assert!((w[0] as f64 - (c.arrival_frame - c.pad_before_ms * 24.0)).abs() <= 1.0, "window {w:?}");
    assert!((w[1] as f64 - (c.arrival_frame + dur + c.pad_after_ms * 24.0)).abs() <= 1.0, "window {w:?}");
    for r in &labels.refs {
        let a = r.arrival_frame.unwrap();
        assert!(a + 0.05 * 24_000.0 <= w[0] as f64 || a >= w[1] as f64, "window {w:?} overlaps a reference chirp at {a}");
    }
    // The audio spans 0.3 s before the first chirp's emission to 0.6 s after the last one's end.
    let span = input.frames as f64 / input.fs as f64;
    assert!((span - (0.3 + p["total_s"].as_f64().unwrap() + 0.6)).abs() < 0.01, "span {span}");
    assert_eq!(std::fs::metadata(sdir.join("audio.pcm")).unwrap().len(), input.frames * 16);
    let input_text = std::fs::read_to_string(sdir.join("input.json")).unwrap();
    for leak in ["seed", "emit", "whistle", "spec", "f0", "label", "pad", "refs", "arrival"] {
        assert!(!input_text.contains(leak), "input.json mentions {leak}");
    }
    let index = std::fs::read_to_string(ddir.join("index.jsonl")).unwrap();
    let line2 = format!(r#"{{"sample_id":"{sample2}","flag":"ok","n_calls":1}}"#);
    assert_eq!(index.trim(), format!("{{\"sample_id\":\"{sample}\",\"flag\":\"ok\",\"n_calls\":1}}\n{line2}"));
    let spec: serde_json::Value = serde_json::from_slice(&std::fs::read(ddir.join("dataset.json")).unwrap()).unwrap();
    assert_eq!((spec["schema"].as_u64(), spec["name"].as_str(), spec["kind"].as_str()), (Some(1), Some("thrush"), Some("thrush")));
    assert_eq!(spec["generator"]["mean_pitch_hz"], serde_json::json!([2000.0, 3500.0]));
    assert!(shared.lock().unwrap().session.is_none(), "no calibration session");

    // dataset_get lists it; the archive holds dataset.json and the sample's files.
    ws_message(&hub, r#"{"t":"dataset_get","name":"thrush"}"#, &tx);
    let info = next(&mut rx, "dataset_info").await;
    assert_eq!(info["samples"].as_array().unwrap().len(), 2, "{info}");
    let resp = archive_response(dir.clone(), "thrush".into()).await;
    assert_eq!(resp.status(), StatusCode::OK);
    let len: usize = resp.headers()[header::CONTENT_LENGTH].to_str().unwrap().parse().unwrap();
    let body = axum::body::to_bytes(resp.into_body(), 64 << 20).await.unwrap();
    assert_eq!(body.len(), len);
    assert_eq!(&body[..19], b"thrush/dataset.json");
    let tar = dir.join("t.tar");
    std::fs::write(&tar, &body).unwrap();
    if let Ok(out) = std::process::Command::new("tar").arg("-tf").arg(&tar).output() {
        let list = String::from_utf8_lossy(&out.stdout);
        assert!(out.status.success() && list.contains(&format!("thrush/samples/{sample}/audio.pcm")) && list.contains(&format!("thrush/samples/{sample}/labels.json")) && list.contains("thrush/index.jsonl"), "{list}");
    }
    assert_eq!(archive_response(dir.clone(), "../x".into()).await.status(), StatusCode::BAD_REQUEST);
    assert_eq!(archive_response(dir.clone(), "nope".into()).await.status(), StatusCode::NOT_FOUND);

    // A new dataset; bad ranges are refused.
    ws_message(&hub, r#"{"t":"dataset_save","name":"warbler-fast","kind":"warbler","generator":{"dur_s":0.075,"dev_hz":750,"mean_pitch_hz":[5250,6750],"cycles":[20,50],"cycles_dist":"uniform"}}"#, &tx);
    let l = next(&mut rx, "dataset_list").await;
    assert_eq!(l["datasets"].as_array().unwrap().len(), 3, "{l}");
    ws_message(&hub, r#"{"t":"dataset_save","name":"bad","kind":"warbler","generator":{"dur_s":0.075,"dev_hz":750,"mean_pitch_hz":[5250,6750],"cycles":[20,90],"cycles_dist":"uniform"}}"#, &tx);
    assert_eq!(next(&mut rx, "dataset_list").await["t"], "dataset_error");
    // A dataset with samples keeps its ranges.
    ws_message(&hub, r#"{"t":"dataset_save","name":"thrush","kind":"thrush","generator":{"dur_s":0.25,"span_hz":1500,"mean_pitch_hz":[2500,3000],"harmonic":0.1}}"#, &tx);
    let e = next(&mut rx, "dataset_list").await;
    assert!(e["error"].as_str().unwrap().contains("already has samples"), "{e}");

    // While a calibration run is chirping, samples are refused and the run is left alone.
    {
        let mut st = shared.lock().unwrap();
        st.start_session("test", 21.0, pacal_core::signals::CallSpec::default(), None, "test").unwrap();
        st.add_emit(1, now_us(), None).unwrap();
    }
    feed(&mut emu, 2.0 + p["total_s"].as_f64().unwrap() + 1.4, &[], &mut rng);
    ws_message(&hub, r#"{"t":"dataset_plan","name":"thrush"}"#, &tx);
    let e = next(&mut rx, "dataset_plan").await;
    assert!(e["error"].as_str().unwrap().contains("chirping"), "{e}");
    assert_eq!(e["code"], "refused", "{e}");
    assert_eq!(shared.lock().unwrap().session.as_ref().unwrap().emits.len(), 1);

    // Deleting a sample (e.g. a ceiling-aliased chirp): moved to deleted/, out of the dataset.
    let m = serde_json::json!({"t": "dataset_delete", "name": "thrush", "sample_id": sample.clone(), "reason": "test"}).to_string();
    ws_message(&hub, &m, &tx);
    let d = next(&mut rx, "dataset_deleted").await;
    assert_eq!(d["sample_id"], serde_json::Value::from(sample.clone()), "{d}");
    let info = next(&mut rx, "dataset_info").await;
    assert_eq!(info["samples"].as_array().unwrap().len(), 1, "{info}");
    assert!(dir.join("datasets/thrush/deleted").join(&sample).join("labels.json").exists());
    assert!(!dir.join("datasets/thrush/samples").join(&sample).exists());
    assert_eq!(std::fs::read_to_string(ddir.join("index.jsonl")).unwrap(), format!("{line2}\n"), "the other sample's index line is kept");
    ws_message(&hub, r#"{"t":"dataset_delete","name":"thrush","sample_id":"20261203-000000-none"}"#, &tx);
    assert_eq!(next(&mut rx, "dataset_deleted").await["t"], "dataset_error");
    tokio::time::sleep(std::time::Duration::from_millis(300)).await;
    let _ = std::fs::remove_dir_all(&dir);
}
