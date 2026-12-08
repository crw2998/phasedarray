fn main() {
    // These names occur inside esp-idf-sys's exported app descriptor macro.
    // sysenv exports their values; Cargo also needs their names registered for
    // Rust's cfg checker in the destination crate where that macro expands.
    for name in [
        "esp_idf_app_compile_time_date", "esp_idf_app_reproducible_build",
        "esp_idf_version_patch_at_least_5_1_7", "esp_idf_version_patch_at_least_5_2_3",
        "esp_idf_version_patch_at_least_5_3_2", "esp_idf_version_at_least_5_3_2",
        "esp_idf_version_at_least_5_4_0", "esp_idf_version_at_least_6_1_0",
        "esp_idf_idf_target_linux", "esp_idf_app_build_type_pure_ram_app",
    ] {
        println!("cargo:rustc-check-cfg=cfg({name})");
    }
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("espidf") {
        embuild::espidf::sysenv::output();
    }
}
