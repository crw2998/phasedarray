use std::process::Command;

fn main() {
    embuild::espidf::sysenv::output();
    // Firmware id for the READY line, X-Pacal-Firmware and telemetry:
    // git short sha, "-dirty" if the firmware or protocol sources differ
    // from it, "nogit" outside a checkout.
    let git = |args: &[&str]| Command::new("git").args(args).output().ok().filter(|o| o.status.success()).map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string());
    let sha = git(&["rev-parse", "--short", "HEAD"]).unwrap_or_else(|| "nogit".into());
    let dirty = git(&["status", "--porcelain", "--", "..", "../../calibration/proto"]).map(|s| !s.is_empty()).unwrap_or(false);
    println!("cargo:rustc-env=PACAL_GIT_SHA={sha}{}", if dirty { "-dirty" } else { "" });
    for p in ["../../.git/HEAD", "../../.git/index", "src", "build.rs", "../rust-logic/src", "../native_pdm.c", "../../calibration/proto/src"] {
        println!("cargo:rerun-if-changed={p}");
    }
}
