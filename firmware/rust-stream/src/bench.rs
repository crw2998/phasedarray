//! `bench`: Rice coder and halfband timing on this device (console, main
//! thread on core 0; Wi-Fi keeps running, so the minimum of several runs is
//! reported). Per 100 ms of 8-channel audio.

use esp_idf_svc::sys;
use pacal_proto::halfband::Decimator;

fn now_us() -> i64 {
    unsafe { sys::esp_timer_get_time() }
}

/// A buffer of `n` i16 in internal RAM or PSRAM (leaked for the bench run).
fn buf(n: usize, internal: bool) -> Option<&'static mut [i16]> {
    let caps = if internal { sys::MALLOC_CAP_INTERNAL } else { sys::MALLOC_CAP_SPIRAM } | sys::MALLOC_CAP_8BIT;
    let p = unsafe { sys::heap_caps_malloc(n * 2, caps) } as *mut i16;
    (!p.is_null()).then(|| unsafe { std::slice::from_raw_parts_mut(p, n) })
}

fn free(b: &mut [i16]) {
    unsafe { sys::heap_caps_free(b.as_mut_ptr() as *mut _) };
}

fn min_us(runs: usize, mut f: impl FnMut()) -> f64 {
    let mut best = i64::MAX;
    for _ in 0..runs {
        let t = now_us();
        f();
        best = best.min(now_us() - t);
    }
    best as f64
}

pub fn run() {
    println!("PACAL BENCH start (per 100 ms of 8-channel audio; min of 5 runs; core 0 with Wi-Fi running)");
    let frames = 960usize; // a 20 ms packet at 48 kHz
    let mut out: Vec<u8> = Vec::with_capacity(frames * 8 * 3 + 64);
    let mut scratch: Vec<i32> = Vec::with_capacity(frames);
    for (label, peak) in [("quiet (peak 40)", 40i32), ("loud (peak 12000)", 12000)] {
        for internal in [true, false] {
            let Some(s) = buf(frames * 8, internal) else {
                println!("PACAL BENCH no memory");
                return;
            };
            let mut r: u32 = 12345;
            for v in s.iter_mut() {
                r ^= r << 13;
                r ^= r >> 17;
                r ^= r << 5;
                *v = ((((r >> 16) * (2 * peak as u32 + 1)) >> 16) as i32 - peak) as i16;
            }
            let mut bytes = 0;
            let t_ref = min_us(5, || {
                out.clear();
                pacal_proto::codec::encode(s, &mut out, &mut scratch);
                bytes = out.len();
            });
            let t_fast = min_us(5, || {
                out.clear();
                pacal_fw_logic::fastenc::encode(s, &mut out, &mut scratch);
            });
            // 5 packets of 20 ms per 100 ms.
            println!(
                "PACAL BENCH {label}, input in {}: encode per 100 ms @48 kHz: ref {:.1} ms, fast {:.1} ms (x{:.2}); {} B/packet ({:.0} kB/s)",
                if internal { "internal RAM" } else { "PSRAM" },
                t_ref * 5.0 / 1000.0,
                t_fast * 5.0 / 1000.0,
                t_ref / t_fast,
                bytes,
                bytes as f64 * 50.0 / 1000.0
            );
            free(s);
        }
    }
    // Halfband: 100 ms at 48 kHz in, 24 kHz out.
    if let Some(input) = buf(4800 * 8, false) {
        for (i, v) in input.iter_mut().enumerate() {
            *v = (i as i16).wrapping_mul(31);
        }
        let mut y: Vec<i16> = Vec::with_capacity(2401 * 8);
        let t = min_us(3, || {
            y.clear();
            Decimator::new().process(input, &mut y);
        });
        println!("PACAL BENCH halfband per 100 ms (48 -> 24 kHz, PSRAM input): {:.1} ms", t / 1000.0);
        free(input);
    }
    println!("PACAL BENCH done");
}
