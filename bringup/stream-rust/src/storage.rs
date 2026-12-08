//! SDMMC mounting and atomic publication of verified PCM WAV recordings.

#[cfg(target_os = "espidf")]
use anyhow::bail;
use anyhow::{ensure, Context, Result};
use crc32fast::Hasher;
#[cfg(target_os = "espidf")]
use esp_idf_svc::sys;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
#[cfg(target_os = "espidf")]
use std::ptr;
use std::thread;
use std::time::Duration;

const SD_ROOT: &str = "/sdcard";
#[cfg(target_os = "espidf")]
const MOUNT_PATH: &[u8] = b"/sdcard\0";
const FRAME_BYTES: u32 = 16;

#[cfg(target_os = "espidf")]
fn check(code: sys::esp_err_t, operation: &'static str) -> Result<()> {
    ensure!(code == sys::ESP_OK, "{operation}: ESP-IDF error {code}");
    Ok(())
}

/// Owns the SD mount. The caller must join file workers and drop all open files
/// before explicit unmount or drop, as with any embedded VFS mount owner.
#[cfg(target_os = "espidf")]
pub struct SdCard {
    card: *mut sys::sdmmc_card_t,
}

#[cfg(target_os = "espidf")]
impl SdCard {
    pub fn mount() -> Result<Self> {
        let detect = sys::gpio_config_t {
            pin_bit_mask: 1_u64 << 48,
            mode: sys::gpio_mode_t_GPIO_MODE_INPUT,
            ..Default::default()
        };
        unsafe {
            check(sys::gpio_config(&detect), "SD card detect GPIO")?;
            ensure!(sys::gpio_get_level(48) == 0, "SD card is not inserted");
        }
        // This is SDMMC_HOST_DEFAULT() from the pinned ESP-IDF v5.5.1 header,
        // written explicitly so no application C shim or opaque macro is used.
        let host = sys::sdmmc_host_t {
            flags: (1 << 0) | (1 << 1) | (1 << 2) | (1 << 4) | (1 << 5),
            slot: 1,
            max_freq_khz: 20000,
            io_voltage: 3.3,
            init: Some(sys::sdmmc_host_init),
            set_bus_width: Some(sys::sdmmc_host_set_bus_width),
            get_bus_width: Some(sys::sdmmc_host_get_slot_width),
            set_bus_ddr_mode: Some(sys::sdmmc_host_set_bus_ddr_mode),
            set_card_clk: Some(sys::sdmmc_host_set_card_clk),
            set_cclk_always_on: Some(sys::sdmmc_host_set_cclk_always_on),
            do_transaction: Some(sys::sdmmc_host_do_transaction),
            __bindgen_anon_1: sys::sdmmc_host_t__bindgen_ty_1 {
                deinit_p: Some(sys::sdmmc_host_deinit_slot),
            },
            io_int_enable: Some(sys::sdmmc_host_io_int_enable),
            io_int_wait: Some(sys::sdmmc_host_io_int_wait),
            get_real_freq: Some(sys::sdmmc_host_get_real_freq),
            set_input_delay: Some(sys::sdmmc_host_set_input_delay),
            check_buffer_alignment: Some(sys::sdmmc_host_check_buffer_alignment),
            is_slot_set_to_uhs1: Some(sys::sdmmc_host_is_slot_set_to_uhs1),
            ..Default::default()
        };
        let slot = sys::sdmmc_slot_config_t {
            clk: 39,
            cmd: 38,
            d0: 40,
            d1: 41,
            d2: 42,
            d3: 8,
            d4: -1,
            d5: -1,
            d6: -1,
            d7: -1,
            __bindgen_anon_1: sys::sdmmc_slot_config_t__bindgen_ty_1 { gpio_cd: 48 },
            __bindgen_anon_2: sys::sdmmc_slot_config_t__bindgen_ty_2 { gpio_wp: -1 },
            width: 4,
            flags: 0,
        };
        let mount = sys::esp_vfs_fat_mount_config_t {
            format_if_mount_failed: false,
            max_files: 4,
            ..Default::default()
        };
        let mut card = Self {
            card: ptr::null_mut(),
        };
        unsafe {
            check(
                sys::esp_vfs_fat_sdmmc_mount(
                    MOUNT_PATH.as_ptr().cast(),
                    &host,
                    (&slot as *const sys::sdmmc_slot_config_t).cast(),
                    &mount,
                    &mut card.card,
                ),
                "mount SD card without formatting",
            )?;
        }
        ensure!(!card.card.is_null(), "SD mount returned no card");
        println!("ARRAY NOTE SD mounted: 4-bit SDMMC at 20 MHz; formatting disabled.");
        Ok(card)
    }

    pub fn unmount(&mut self) -> Result<()> {
        ensure!(!self.card.is_null(), "SD card is not mounted");
        let status =
            unsafe { sys::esp_vfs_fat_sdcard_unmount(MOUNT_PATH.as_ptr().cast(), self.card) };
        // IDF owns/frees the card descriptor during unmount. Never retry using
        // a possibly freed descriptor, including when the SDK reports an error.
        self.card = ptr::null_mut();
        check(status, "unmount SD card")
    }
}

#[cfg(target_os = "espidf")]
impl Drop for SdCard {
    fn drop(&mut self) {
        if !self.card.is_null() {
            let _ = self.unmount();
        }
    }
}

pub struct Recording {
    directory: PathBuf,
    temporary: PathBuf,
    header: [u8; 44],
    file: Option<File>,
    verified: bool,
}

impl Recording {
    pub fn begin(payload_bytes: u32) -> Result<Self> {
        Self::begin_at(Path::new(SD_ROOT), payload_bytes)
    }

    fn begin_at(root: &Path, payload_bytes: u32) -> Result<Self> {
        ensure!(
            payload_bytes > 0 && payload_bytes % FRAME_BYTES == 0,
            "PCM size must contain complete frames"
        );
        ensure!(payload_bytes <= u32::MAX - 36, "PCM size exceeds WAV limit");
        let mut selected = None;
        for index in 1..=99999 {
            let directory = root.join(format!("REC{index:05}"));
            match fs::create_dir(&directory) {
                Ok(()) => {
                    selected = Some(directory);
                    break;
                }
                Err(error) if error.kind() == io::ErrorKind::AlreadyExists => {}
                Err(error) => return Err(error).context("create recording directory"),
            }
            if index % 100 == 0 {
                thread::sleep(Duration::from_millis(10));
            }
        }
        let directory = selected.context("no unused RECnnnnn recording directory")?;
        let temporary = directory.join("AUDIO.TMP");
        let header = crate::wire::wav_header(payload_bytes);
        let mut file = OpenOptions::new()
            .create_new(true)
            .read(true)
            .write(true)
            .open(&temporary)
            .context("create temporary WAV")?;
        file.write_all(&header).context("write WAV header")?;
        Ok(Self {
            directory,
            temporary,
            header,
            file: Some(file),
            verified: false,
        })
    }

    pub fn directory(&self) -> &Path {
        &self.directory
    }

    /// Transfer the sole writer handle to the SD task. Join that task and close
    /// its file before calling verify or dropping the mount owner.
    pub fn take_file(&mut self) -> Result<File> {
        self.file
            .take()
            .context("SD writer file already transferred")
    }

    pub fn verify(&mut self, bytes: u32, crc: u32, scratch: &mut [u8]) -> Result<()> {
        self.verified = false;
        ensure!(
            bytes > 0 && bytes % FRAME_BYTES == 0 && bytes <= u32::MAX - 36,
            "invalid expected PCM size"
        );
        ensure!(self.file.is_none(), "SD writer was not transferred/closed");
        ensure!(!scratch.is_empty(), "empty SD verification scratch buffer");
        ensure!(
            self.header == crate::wire::wav_header(bytes),
            "recording size changed"
        );
        let mut source = File::open(&self.temporary).context("reopen SD recording")?;
        ensure!(
            source.metadata()?.len() == u64::from(bytes) + 44,
            "SD WAV size mismatch"
        );
        let mut header = [0_u8; 44];
        source
            .read_exact(&mut header)
            .context("read SD WAV header")?;
        ensure!(header == self.header, "SD WAV header mismatch");
        let mut actual = Hasher::new();
        let mut remaining = bytes as usize;
        let mut since_yield = 0;
        while remaining > 0 {
            let wanted = remaining.min(scratch.len());
            source
                .read_exact(&mut scratch[..wanted])
                .context("read back SD PCM")?;
            actual.update(&scratch[..wanted]);
            remaining -= wanted;
            since_yield += wanted;
            if since_yield >= 256 * 1024 {
                since_yield = 0;
                thread::sleep(Duration::from_millis(10));
            }
        }
        ensure!(actual.finalize() == crc, "SD PCM CRC mismatch");
        close_file(source).context("close SD verification file")?;
        self.verified = true;
        Ok(())
    }

    pub fn publish(&self, metadata: &str) -> Result<()> {
        ensure!(self.verified, "cannot publish an unverified SD recording");
        let info = self.directory.join("INFO.TXT");
        // Exclusivity failure must preserve any existing metadata, including
        // a prior successful publication. Only unlink a file created by us.
        let mut file = OpenOptions::new()
            .create_new(true)
            .write(true)
            .open(&info)
            .context("create INFO.TXT exclusively")?;
        let result = (|| {
            file.write_all(metadata.as_bytes())?;
            file.sync_all()?;
            close_file(file)?;
            fs::rename(&self.temporary, self.directory.join("AUDIO.WAV"))?;
            Ok::<(), anyhow::Error>(())
        })();
        if result.is_err() {
            let _ = fs::remove_file(&info);
        }
        result.context("publish verified WAV and INFO.TXT")
    }
}

/// std::fs::File's destructor discards close errors. Consume its sole ownership
/// and check the VFS close result explicitly at SD publication boundaries.
#[cfg(target_os = "espidf")]
pub fn close_file(file: File) -> Result<()> {
    use std::os::fd::IntoRawFd;
    let descriptor = file.into_raw_fd();
    let status = unsafe { sys::close(descriptor) };
    if status != 0 {
        bail!("close SD file: {}", io::Error::last_os_error());
    }
    Ok(())
}

#[cfg(not(target_os = "espidf"))]
pub fn close_file(file: File) -> Result<()> {
    drop(file);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Seek, SeekFrom};
    use std::sync::atomic::{AtomicUsize, Ordering};
    use std::time::{SystemTime, UNIX_EPOCH};

    static NEXT_TEMP: AtomicUsize = AtomicUsize::new(0);
    const FIXTURE_CRC: u32 = 656_502_108; // Python zlib.crc32(fixture), independent fixture.

    struct TempDir(PathBuf);
    impl TempDir {
        fn new() -> Self {
            let stamp = SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos();
            let sequence = NEXT_TEMP.fetch_add(1, Ordering::Relaxed);
            let path = std::env::temp_dir().join(format!(
                "array-rust-storage-{}-{stamp}-{sequence}",
                std::process::id()
            ));
            fs::create_dir(&path).unwrap();
            Self(path)
        }
    }
    impl Drop for TempDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    fn fixture() -> Vec<u8> {
        b"123456789abcdefg".repeat(6)
    }

    fn write_fixture(root: &Path) -> Recording {
        let mut recording = Recording::begin_at(root, 96).unwrap();
        let mut file = recording.take_file().unwrap();
        file.write_all(&fixture()).unwrap();
        file.sync_all().unwrap();
        close_file(file).unwrap();
        recording
    }

    #[test]
    fn verified_file_has_canonical_header_and_exact_pcm_before_publication() {
        let root = TempDir::new();
        let mut recording = write_fixture(&root.0);
        assert!(!recording.directory().join("AUDIO.WAV").exists());
        assert!(!recording.directory().join("INFO.TXT").exists());
        recording.verify(96, FIXTURE_CRC, &mut [0_u8; 31]).unwrap();
        recording.publish("{\"frames\":6}\n").unwrap();
        let bytes = fs::read(recording.directory().join("AUDIO.WAV")).unwrap();
        assert_eq!(bytes.len(), 140);
        assert_eq!(&bytes[0..4], b"RIFF");
        assert_eq!(u32::from_le_bytes(bytes[4..8].try_into().unwrap()), 132);
        assert_eq!(&bytes[8..16], b"WAVEfmt ");
        assert_eq!(u16::from_le_bytes(bytes[22..24].try_into().unwrap()), 8);
        assert_eq!(
            u32::from_le_bytes(bytes[24..28].try_into().unwrap()),
            48_000
        );
        assert_eq!(u16::from_le_bytes(bytes[32..34].try_into().unwrap()), 16);
        assert_eq!(&bytes[36..40], b"data");
        assert_eq!(u32::from_le_bytes(bytes[40..44].try_into().unwrap()), 96);
        assert_eq!(&bytes[44..], fixture());
        assert_eq!(
            fs::read_to_string(recording.directory().join("INFO.TXT")).unwrap(),
            "{\"frames\":6}\n"
        );
        assert!(!recording.directory().join("AUDIO.TMP").exists());
    }

    #[test]
    fn corrupted_pcm_is_retained_as_temporary_and_never_published() {
        let root = TempDir::new();
        let mut recording = write_fixture(&root.0);
        let mut file = OpenOptions::new()
            .write(true)
            .open(&recording.temporary)
            .unwrap();
        file.seek(SeekFrom::Start(45)).unwrap();
        file.write_all(b"!").unwrap();
        close_file(file).unwrap();
        assert!(recording.verify(96, FIXTURE_CRC, &mut [0_u8; 32]).is_err());
        assert!(recording.publish("{}").is_err());
        assert!(recording.temporary.exists());
        assert!(!recording.directory().join("AUDIO.WAV").exists());
        assert!(!recording.directory().join("INFO.TXT").exists());
    }

    #[test]
    fn header_size_and_expected_crc_each_gate_publication() {
        let root = TempDir::new();
        let mut wrong_header = write_fixture(&root.0);
        let mut file = OpenOptions::new()
            .write(true)
            .open(&wrong_header.temporary)
            .unwrap();
        file.write_all(b"NOPE").unwrap();
        close_file(file).unwrap();
        assert!(wrong_header
            .verify(96, FIXTURE_CRC, &mut [0_u8; 32])
            .is_err());
        let mut short = write_fixture(&root.0);
        OpenOptions::new()
            .write(true)
            .open(&short.temporary)
            .unwrap()
            .set_len(139)
            .unwrap();
        assert!(short.verify(96, FIXTURE_CRC, &mut [0_u8; 32]).is_err());
        let mut wrong_crc = write_fixture(&root.0);
        assert!(wrong_crc
            .verify(96, FIXTURE_CRC ^ 1, &mut [0_u8; 32])
            .is_err());
        assert!(wrong_crc
            .verify(u32::MAX, FIXTURE_CRC, &mut [0_u8; 32])
            .is_err());
        assert!(wrong_crc.publish("{}").is_err());
    }

    #[test]
    fn recording_names_and_existing_metadata_are_never_overwritten() {
        let root = TempDir::new();
        let mut first = write_fixture(&root.0);
        let second = write_fixture(&root.0);
        assert_eq!(first.directory().file_name().unwrap(), "REC00001");
        assert_eq!(second.directory().file_name().unwrap(), "REC00002");
        assert!(first.publish("{}").is_err());
        first.verify(96, FIXTURE_CRC, &mut [0_u8; 32]).unwrap();
        let info = first.directory().join("INFO.TXT");
        fs::write(&info, b"existing metadata").unwrap();
        assert!(first.publish("new metadata").is_err());
        assert_eq!(fs::read(info).unwrap(), b"existing metadata");
        assert!(first.temporary.exists());
        assert!(!first.directory().join("AUDIO.WAV").exists());
    }
}
