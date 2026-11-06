//! Native PDM -> preallocated PSRAM -> SD spool, with concurrent HTTPS upload.
mod buffer;
mod hardware;
mod network;

esp_idf_svc::sys::esp_app_desc! {} // Version/project identify this Rust binary.

use anyhow::{anyhow, ensure, Context, Result};
use array_stream_rust::{
    config::Config,
    queue::{FrameBlock, Pool},
    spool::Spool,
    storage,
    wire::{FRAME_BYTES, RATE},
};
use buffer::Buffer;
use esp_idf_svc::{
    hal::{cpu::Core, peripherals::Peripherals, task::thread::ThreadSpawnConfiguration},
    sys,
};
use serde_json::json;
use std::{
    sync::{
        atomic::{AtomicBool, AtomicU32, Ordering},
        mpsc::{self, Receiver, SyncSender},
        Arc,
    },
    thread::{self, Scope, ScopedJoinHandle},
    time::{Duration, Instant},
};

const BLOCK: usize = 16384;
const BLOCKS: usize = 256;

const _: () = {
    assert!(sys::CONFIG_LWIP_TCP_SND_BUF_DEFAULT >= 115200);
    assert!(sys::CONFIG_MBEDTLS_SSL_OUT_CONTENT_LEN >= 16384);
    assert!(sys::CONFIG_ESP_SYSTEM_EVENT_TASK_STACK_SIZE >= 12288);
};

#[derive(Default)]
struct Progress {
    frames: AtomicU32,
    sd_bytes: AtomicU32,
    net_bytes: AtomicU32,
    sd_high_water: AtomicU32,
    net_high_water: AtomicU32,
    max_sd_write_us: AtomicU32,
    max_net_write_us: AtomicU32,
    ring_overruns: AtomicU32,
    net_bytes_at_capture_end: AtomicU32,
    capture_done: AtomicBool,
    abort: AtomicBool,
}
struct CaptureReport {
    frames: u32,
    crc: u32,
    elapsed_us: u64,
    ended: Instant,
    error: Option<String>,
}
struct UploadReport {
    crc: Option<u32>,
    bytes: u32,
    elapsed_us: u64,
    ended: Instant,
    error: Option<String>,
}
fn micros(duration: Duration) -> u64 {
    duration.as_micros().min(u64::MAX as u128) as u64
}
fn load(value: &AtomicU32) -> u32 {
    value.load(Ordering::Acquire)
}

fn spawn_on<'scope, 'env, F, T>(
    scope: &'scope Scope<'scope, 'env>,
    name: &str,
    core: Core,
    priority: u8,
    stack: usize,
    work: F,
) -> Result<ScopedJoinHandle<'scope, T>>
where
    F: FnOnce() -> T + Send + 'scope,
    T: Send + 'scope,
{
    let previous = ThreadSpawnConfiguration::get().unwrap_or_default();
    ThreadSpawnConfiguration {
        priority,
        stack_size: stack,
        pin_to_core: Some(core),
        inherit: false,
        ..ThreadSpawnConfiguration::default()
    }
    .set()?;
    let spawned = thread::Builder::new()
        .name(name.into())
        .stack_size(stack)
        .spawn_scoped(scope, work);
    if let Err(error) = previous.set() {
        // The new scoped thread already exists. Preserve its handle so that
        // restoration failure cannot skip verification of a completed run.
        println!("ARRAY NOTE restoring parent thread settings failed: {error}");
    }
    Ok(spawned?)
}

fn capture(
    pool: Pool<Buffer>,
    output: SyncSender<Arc<FrameBlock<Buffer>>>,
    progress: Arc<Progress>,
    seconds: u32,
    qualified: bool,
) -> CaptureReport {
    let mut pdm = None;
    let mut frames = 0;
    let mut crc = crc32fast::Hasher::new();
    let mut began = Instant::now();
    let result = (|| -> Result<()> {
        pdm = Some(hardware::PdmCapture::start(qualified)?);
        began = Instant::now();
        while frames < seconds * RATE {
            ensure!(
                !progress.abort.load(Ordering::Acquire),
                "capture aborted by output failure or timeout"
            );
            ensure!(!hardware::boot_pressed(), "BOOT aborted capture");
            ensure!(
                began.elapsed() < Duration::from_secs(u64::from(seconds) + 3),
                "acquisition timeout"
            );
            let mut block = pool.try_acquire().map_err(|_| {
                progress.ring_overruns.fetch_add(1, Ordering::Relaxed);
                anyhow!("SD capture buffer pool exhausted")
            })?;
            progress
                .sd_high_water
                .fetch_max((pool.outstanding() * BLOCK) as u32, Ordering::Relaxed);
            let remaining = ((seconds * RATE - frames) as usize) * FRAME_BYTES;
            let length = BLOCK.min(remaining);
            let received = pdm.as_mut().unwrap().read(&mut block[..length])?;
            ensure!(
                received == length && received % FRAME_BYTES == 0,
                "incomplete PDM block"
            );
            crc.update(&block[..received]);
            frames += (received / FRAME_BYTES) as u32;
            progress.frames.store(frames, Ordering::Release);
            output
                .try_send(block.publish(received))
                .map_err(|_| anyhow!("SD writer disconnected or queue full"))?;
        }
        let elapsed = began.elapsed();
        ensure!(
            elapsed >= Duration::from_micros(u64::from(seconds) * 900_000)
                && elapsed <= Duration::from_micros(u64::from(seconds) * 1_100_000),
            "acquisition duration outside tolerance"
        );
        Ok(())
    })();
    let elapsed_us = micros(began.elapsed());
    let stop = pdm.as_mut().map(|pdm| pdm.stop()).transpose();
    hardware::power_off();
    let ended = Instant::now();
    progress
        .net_bytes_at_capture_end
        .store(load(&progress.net_bytes), Ordering::Release);
    progress.capture_done.store(true, Ordering::Release);
    let error = result
        .err()
        .or_else(|| stop.err())
        .map(|error| format!("{error:#}"));
    if let Some(error) = &error {
        println!("ARRAY ERROR capture: {error}; power and clocks OFF.");
    }
    drop(output);
    CaptureReport {
        frames,
        crc: crc.finalize(),
        elapsed_us,
        ended,
        error,
    }
}

fn write_sd(
    input: Receiver<Arc<FrameBlock<Buffer>>>,
    spool: Arc<Spool>,
    progress: Arc<Progress>,
    scratch: &mut [u8],
) -> Result<()> {
    let result = (|| -> Result<()> {
        for block in input {
            let began = Instant::now();
            let length = block.len();
            scratch[..length].copy_from_slice(&block.buffer()[..length]);
            // Release PSRAM ownership before card I/O; the private internal
            // DMA-capable scratch remains valid throughout that operation.
            drop(block);
            spool.append(&scratch[..length])?;
            progress
                .max_sd_write_us
                .fetch_max(micros(began.elapsed()) as u32, Ordering::Relaxed);
            let bytes =
                progress.sd_bytes.fetch_add(length as u32, Ordering::AcqRel) + length as u32;
            progress.net_high_water.fetch_max(
                bytes.saturating_sub(load(&progress.net_bytes)),
                Ordering::Relaxed,
            );
        }
        Ok(())
    })();
    let synced = spool.finish(); // Always wake the uploader, including on error.
    if result.is_err() || synced.is_err() {
        progress.abort.store(true, Ordering::Release);
    }
    result.and(synced.context("synchronize SD file"))
}

fn upload_audio(
    mut upload: network::Upload,
    spool: Arc<Spool>,
    progress: Arc<Progress>,
    mut scratch: Buffer,
    expected: u32,
) -> UploadReport {
    let began = Instant::now();
    let mut bytes = 0;
    let result = (|| -> Result<u32> {
        loop {
            ensure!(
                !progress.abort.load(Ordering::Acquire),
                "upload cancelled by SD failure or worker timeout"
            );
            let got = spool.read_at(bytes, &mut scratch)?;
            if got == 0 {
                break;
            }
            let write_began = Instant::now();
            upload.write_all(&scratch[..got])?;
            progress
                .max_net_write_us
                .fetch_max(micros(write_began.elapsed()) as u32, Ordering::Relaxed);
            bytes += got as u32;
            debug_assert_eq!(upload.bytes_sent(), bytes);
            progress.net_bytes.store(bytes, Ordering::Release);
        }
        ensure!(
            bytes == expected,
            "capture ended before expected upload length"
        );
        let receipt = upload.finish(expected)?;
        ensure!(receipt.bytes == expected, "receiver byte count changed");
        Ok(receipt.crc32)
    })();
    let ended = Instant::now();
    let (crc, error) = match result {
        Ok(crc) => (Some(crc), None),
        Err(error) => (None, Some(format!("{error:#}"))),
    };
    if let Some(error) = &error {
        println!("ARRAY ERROR upload: {error}; SD recording continues independently.");
    }
    UploadReport {
        crc,
        bytes,
        elapsed_us: micros(ended.duration_since(began)),
        ended,
        error,
    }
}

fn recording_test(gate: &mut hardware::SourceGate, wifi: &mut network::Wifi) -> Result<()> {
    let mut card = storage::SdCard::mount()?;
    let result = (|| -> Result<()> {
        let config = Config::read("/sdcard/CONFIG.TXT")?;
        println!(
            "ARRAY NOTE CONFIG.TXT loaded; seconds={}; credentials stay in RAM.",
            config.seconds
        );
        wifi.connect(&config)?;
        let expected = config.seconds * RATE * FRAME_BYTES as u32;
        let buffers = (0..BLOCKS)
            .map(|_| Buffer::psram(BLOCK))
            .collect::<Result<Vec<_>>>()?;
        let pool = Pool::from_buffers(buffers);
        let upload_scratch = Buffer::internal(BLOCK)?;
        let mut verify_scratch = Buffer::internal(BLOCK)?;
        let mut recording = storage::Recording::begin(expected)?;
        let spool = Arc::new(Spool::new(recording.take_file()?, expected));
        let network::Session { id, upload } = network::Session::begin(&config)?;
        let qualified = gate.qualified()?;
        ensure!(qualified, "CC/fault source qualification failed");
        println!(
            "ARRAY NOTE internal free={} largest={} bytes",
            unsafe {
                sys::heap_caps_get_free_size(sys::MALLOC_CAP_INTERNAL | sys::MALLOC_CAP_8BIT)
            },
            unsafe {
                sys::heap_caps_get_largest_free_block(
                    sys::MALLOC_CAP_INTERNAL | sys::MALLOC_CAP_8BIT,
                )
            }
        );
        let progress = Arc::new(Progress::default());
        println!(
            "ARRAY E2E BEGIN rust id={id} seconds={} folder={} buffer_bytes={} upload_spool=sd",
            config.seconds,
            recording.directory().display(),
            BLOCK * BLOCKS
        );
        let started = Instant::now();
        let (captured, sd_result, uploaded, worker_timeout) = thread::scope(
            |scope| -> Result<_> {
                // On a spawn error this channel's sender drops before scoped joining,
                // allowing every started worker to finish before card unmount.
                let (tx, rx) = mpsc::sync_channel(BLOCKS);
                let sd_spool = spool.clone();
                let sd_progress = progress.clone();
                let sd_scratch = &mut *verify_scratch;
                let sd = spawn_on(scope, "rust_audio_sd", Core::Core0, 8, 8192, move || {
                    write_sd(rx, sd_spool, sd_progress, sd_scratch)
                })?;
                let net_spool = spool.clone();
                let net_progress = progress.clone();
                let net = spawn_on(
                    scope,
                    "rust_audio_upload",
                    Core::Core0,
                    6,
                    12288,
                    move || upload_audio(upload, net_spool, net_progress, upload_scratch, expected),
                )?;
                let capture_progress = progress.clone();
                let seconds = config.seconds;
                let producer = spawn_on(
                    scope,
                    "rust_audio_capture",
                    Core::Core1,
                    20,
                    8192,
                    move || capture(pool, tx, capture_progress, seconds, qualified),
                )?;
                let mut last_report = Instant::now();
                let mut last_net = 0;
                let mut worker_timeout = false;
                while !producer.is_finished() || !sd.is_finished() || !net.is_finished() {
                    thread::sleep(Duration::from_millis(100));
                    let now = Instant::now();
                    if now.duration_since(last_report) >= Duration::from_secs(5) {
                        let frames = load(&progress.frames);
                        let sd_bytes = load(&progress.sd_bytes);
                        let net_bytes = load(&progress.net_bytes);
                        let net_bps = (u64::from(net_bytes.saturating_sub(last_net)) * 1_000_000
                            / micros(now.duration_since(last_report)))
                            as u32;
                        println!("ARRAY E2E progress frames={frames} sd_bytes={sd_bytes} net_bytes={net_bytes} pending_sd_bytes={} upload_backlog_bytes={} net_Bps={net_bps} required_Bps=768000 capture_done={}", (frames * FRAME_BYTES as u32).saturating_sub(sd_bytes), sd_bytes.saturating_sub(net_bytes), progress.capture_done.load(Ordering::Acquire) as u8);
                        last_net = net_bytes;
                        last_report = now;
                    }
                    if !worker_timeout
                        && started.elapsed() > Duration::from_secs(u64::from(seconds) + 90)
                    {
                        progress.abort.store(true, Ordering::Release);
                        hardware::power_off();
                        println!("ARRAY ERROR worker_timeout; microphone power/clocks OFF; waiting for I/O cleanup.");
                        worker_timeout = true;
                    }
                }
                Ok((
                    producer
                        .join()
                        .map_err(|_| anyhow!("capture thread panicked"))?,
                    sd.join().map_err(|_| anyhow!("SD thread panicked"))?,
                    net.join().map_err(|_| anyhow!("upload thread panicked"))?,
                    worker_timeout,
                ))
            },
        )?;
        let file = Arc::try_unwrap(spool)
            .map_err(|_| anyhow!("spool still borrowed after joining"))?
            .into_file()?;
        let close_result = storage::close_file(file);
        let capture_ok = captured.error.is_none() && captured.frames == config.seconds * RATE;
        let mut sd_verified = capture_ok
            && sd_result.is_ok()
            && close_result.is_ok()
            && load(&progress.sd_bytes) == expected;
        if let Err(error) = &sd_result {
            println!("ARRAY ERROR SD write: {error:#}");
        }
        if let Err(error) = &close_result {
            println!("ARRAY ERROR SD close: {error:#}");
        }
        if sd_verified {
            println!(
                "ARRAY NOTE capture stopped; verifying SD PCM CRC by reading the file back..."
            );
            if let Err(error) = recording.verify(expected, captured.crc, &mut verify_scratch) {
                println!("ARRAY ERROR SD verification: {error:#}");
                sd_verified = false;
            }
        }
        let upload_crc_matches = uploaded.crc == Some(captured.crc) && uploaded.bytes == expected;
        let drain_us = micros(uploaded.ended.saturating_duration_since(captured.ended));
        let metrics = json!({
            "elapsed_us":captured.elapsed_us, "ring_overruns":load(&progress.ring_overruns),
            "sd_high_water_bytes":load(&progress.sd_high_water), "net_high_water_bytes":load(&progress.net_high_water),
            "max_sd_write_us":load(&progress.max_sd_write_us), "max_net_write_us":load(&progress.max_net_write_us),
            "sd_bytes":load(&progress.sd_bytes), "net_bytes":uploaded.bytes,
            "capture_error":if capture_ok {0} else {-1}, "sd_error":if sd_verified {0} else {-1}, "net_error":if upload_crc_matches {0} else {-1},
            "sys_evt_min_free_bytes":wifi.event_stack_free(), "net_elapsed_us":uploaded.elapsed_us,
            "net_average_Bps":if uploaded.elapsed_us>0 {u64::from(uploaded.bytes)*1_000_000/uploaded.elapsed_us} else {0},
            "net_lag_at_capture_end_bytes":(captured.frames * FRAME_BYTES as u32).saturating_sub(load(&progress.net_bytes_at_capture_end)), "upload_drain_us":drain_us, "worker_timeout":worker_timeout
        });
        if sd_verified {
            let metadata = json!({"protocol":1,"mode":"sd_wifi_stream_rust","sample_rate":48000,"slots":8,"bits":16,"mapping":"unverified","capture_id":id,"frames":captured.frames,"bytes":expected,"crc32":captured.crc,"elapsed_us":captured.elapsed_us,"readback_verified":true,"upload_crc_matches":upload_crc_matches,"metrics":metrics});
            if let Err(error) = recording.publish(&(serde_json::to_string(&metadata)? + "\n")) {
                println!("ARRAY ERROR SD publication: {error:#}");
                sd_verified = false;
            }
        }
        let acknowledged = match network::finalize(
            &config,
            &id,
            captured.frames,
            captured.crc,
            capture_ok,
            sd_verified,
            metrics.clone(),
        ) {
            Ok(verified) => verified,
            Err(error) => {
                println!("ARRAY ERROR receiver completion: {error:#}");
                false
            }
        };
        let upload_verified =
            acknowledged && upload_crc_matches && uploaded.error.is_none() && capture_ok;
        wifi.stop()?;
        let unmounted = card.unmount().is_ok();
        let success = capture_ok && sd_verified && upload_verified && unmounted && !worker_timeout;
        println!("ARRAY E2E {} rust id={id} frames={} crc32={} sd_verified={} upload_verified={} card_unmounted={}", if success {"DONE"} else {"FAIL"}, captured.frames, captured.crc, sd_verified as u8, upload_verified as u8, unmounted as u8);
        println!("ARRAY E2E METRICS {metrics}");
        if sd_verified {
            println!(
                "ARRAY NOTE local file {}/AUDIO.WAV",
                recording.directory().display()
            );
        }
        if drain_us > 2_000_000 {
            println!("ARRAY NOTE upload needed {:.3} seconds after capture; the SD spool preserved the complete recording.", drain_us as f64 / 1_000_000.0);
        }
        ensure!(success, "end-to-end verification failed");
        Ok(())
    })();
    hardware::power_off();
    let _ = wifi.stop();
    result
}

fn run() -> Result<()> {
    hardware::init_controls()?;
    let mut gate = hardware::SourceGate::new()?;
    let peripherals = Peripherals::take()?;
    let mut wifi = network::Wifi::new(peripherals.modem)?;
    println!(
        "\nARRAY READY stream_rust version={} PSRAM={}; power_and_clocks_off",
        env!("CARGO_PKG_VERSION"),
        unsafe { sys::esp_psram_get_size() }
    );
    println!("ARRAY NOTE SD root CONFIG.TXT unchanged; short BOOT press/release starts recording, hold during capture to abort.");
    println!("ARRAY NOTE PSRAM capture buffer=4194304 bytes; SD upload spool preserves capture during a slow uplink.");
    let mut pressed = None;
    loop {
        if hardware::boot_pressed() {
            pressed.get_or_insert_with(Instant::now);
        } else if let Some(began) = pressed.take() {
            if (Duration::from_millis(150)..=Duration::from_millis(1500)).contains(&began.elapsed())
            {
                if let Err(error) = recording_test(&mut gate, &mut wifi) {
                    println!("ARRAY ERROR end_to_end_test: {error:#}; power_and_clocks_off");
                }
                while hardware::boot_pressed() {
                    thread::sleep(Duration::from_millis(10));
                }
            }
        }
        thread::sleep(Duration::from_millis(10));
    }
}

fn main() {
    sys::link_patches();
    esp_idf_svc::log::EspLogger::initialize_default();
    let previous_hook = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |info| {
        hardware::power_off();
        previous_hook(info);
    }));
    if let Err(error) = run() {
        hardware::power_off();
        println!("ARRAY ERROR initialization: {error:#}; power_and_clocks_off");
    }
}
