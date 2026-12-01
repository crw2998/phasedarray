//! Capture task (core 1). Drives the validated C component exactly as the
//! bring-up app does (all eight slots, the configured DMA permutation, the
//! USB-supply qualification gate) and keeps reading continuously; frames go
//! through the shared packetizer into the PSRAM ring.
//!
//! A DMA receive-queue overflow stops the C driver (by design); if streaming
//! is still requested the supply gate is re-checked and capture restarts as a
//! new epoch (the server sees FLAG_EPOCH_START and the overflow counter).

use crate::power::{self, Adc, CC_MAX_MV, CC_MIN_MV};
use crate::ring::Ring;
use crate::{config::Config, Status};
use esp_idf_svc::hal::cpu::Core;
use esp_idf_svc::hal::task::thread::ThreadSpawnConfiguration;
use esp_idf_svc::sys::{self, esp_err_t, ESP_OK};
use pacal_fw_logic::packetizer::{Packetizer, Stamp};
use std::sync::atomic::Ordering;
use std::sync::Arc;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

/// `NATIVE_PDM_ERR_DROPPED_FRAME` from native_pdm.h.
const NATIVE_PDM_ERR_DROPPED_FRAME: esp_err_t = 0x7101;
/// native_pdm_read returns at most 128 frames (one DMA descriptor).
const READ_FRAMES: usize = 128;

pub fn spawn(cfg: Config, boot_id: u32, ring: Arc<Ring>, status: Arc<Status>, adc: Adc) {
    ThreadSpawnConfiguration { name: Some(c"pacal-capture"), stack_size: 16 * 1024, priority: 20, pin_to_core: Some(Core::Core1), ..Default::default() }
        .set()
        .expect("thread config");
    std::thread::Builder::new().stack_size(16 * 1024).spawn(move || run(cfg, boot_id, ring, status, adc)).expect("capture thread");
    ThreadSpawnConfiguration::default().set().expect("thread config");
}

fn err_name(e: esp_err_t) -> String {
    if e == NATIVE_PDM_ERR_DROPPED_FRAME {
        return "NATIVE_PDM_ERR_DROPPED_FRAME".into();
    }
    unsafe { std::ffi::CStr::from_ptr(sys::esp_err_to_name(e)) }.to_string_lossy().into_owned()
}

fn unix_us() -> i64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_micros() as i64).unwrap_or(0)
}

fn run(cfg: Config, boot_id: u32, ring: Arc<Ring>, status: Arc<Status>, adc: Adc) {
    let mut pk = Packetizer::new(boot_id, cfg.decim);
    let mut buf = vec![0i16; READ_FRAMES * 8];
    let mut after_overflow = false;
    loop {
        if !status.run.load(Ordering::SeqCst) {
            after_overflow = false;
            std::thread::sleep(Duration::from_millis(50));
            continue;
        }
        // USB supply qualification: 64 calibrated CC samples in the bench
        // window, and /FAULT high (bringup/capture source_allows_capture).
        let qualified = match adc.cc_range_mv(64) {
            Ok((lo, hi)) => {
                println!("PACAL CC calibrated range {lo}..{hi} mV; bench gate {CC_MIN_MV}..{CC_MAX_MV} mV");
                lo >= CC_MIN_MV && hi <= CC_MAX_MV
            }
            Err(e) => {
                println!("PACAL ERROR {e}");
                false
            }
        };
        if !qualified || !power::fault_ok() {
            println!("PACAL ERROR CC_gate_or_power_fault: capture refused, mic power stays off");
            status.run.store(false, Ordering::SeqCst);
            continue;
        }
        if !cfg.portmap.iter().enumerate().all(|(i, _)| cfg.portmap.contains(&(i as u8))) {
            println!("PACAL ERROR portmap is not a permutation");
            status.run.store(false, Ordering::SeqCst);
            continue;
        }
        let e = unsafe { sys::pdm::native_pdm_start(0xff, cfg.portmap.as_ptr(), qualified) };
        if e != ESP_OK {
            println!("PACAL ERROR native_pdm_start {}; power and clocks off", err_name(e));
            status.run.store(false, Ordering::SeqCst);
            std::thread::sleep(Duration::from_secs(1));
            continue;
        }
        pk.new_epoch(after_overflow);
        after_overflow = false;
        status.epoch.store(pk.epoch, Ordering::Relaxed);
        status.dma_overflows.store(pk.dma_overflows, Ordering::Relaxed);
        status.capturing.store(true, Ordering::SeqCst);
        println!("PACAL capture started: epoch {} at {} Hz", pk.epoch, pk.rate);
        let mut reason = "stop requested".to_string();
        while status.run.load(Ordering::SeqCst) {
            let mut frames: usize = 0;
            let e = unsafe { sys::pdm::native_pdm_read(buf.as_mut_ptr(), buf.len(), &mut frames) };
            if e == NATIVE_PDM_ERR_DROPPED_FRAME {
                after_overflow = true;
                reason = "DMA receive overflow (capture restarts as a new epoch)".into();
                break;
            }
            if frames == 0 {
                if e != ESP_OK {
                    reason = format!("native_pdm_read: {}", err_name(e));
                    status.run.store(false, Ordering::SeqCst);
                    break;
                }
                continue;
            }
            let stamp = Stamp {
                timer_us: unsafe { sys::esp_timer_get_time() } as u64,
                unix_us: status.sntp_synced.load(Ordering::Relaxed).then(unix_us),
            };
            pk.feed(&buf[..frames * 8], stamp, |b| {
                let ok = ring.push(b);
                if ok {
                    status.packets_queued.fetch_add(1, Ordering::Relaxed);
                }
                ok
            });
            status.dropped_frames.store(pk.dropped_frames, Ordering::Relaxed);
        }
        let stop = unsafe { sys::pdm::native_pdm_stop() };
        status.capturing.store(false, Ordering::SeqCst);
        if stop == NATIVE_PDM_ERR_DROPPED_FRAME && !after_overflow {
            after_overflow = true;
            reason = "DMA receive overflow at stop".into();
        }
        println!("PACAL capture stopped ({reason}); mic power and clocks off");
        if after_overflow {
            status.dma_overflows.store(pk.dma_overflows + 1, Ordering::Relaxed);
        }
    }
}
