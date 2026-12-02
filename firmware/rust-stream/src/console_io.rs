//! Console input from both ports, and the ROM download-mode reboot.
//!
//! Output: UART0 (GPIO43 TX / GPIO44 RX, 115200 8N1, J3 pins 7/8) is the
//! primary ESP-IDF console and USB-Serial-JTAG the secondary
//! (`CONFIG_ESP_CONSOLE_SECONDARY_USB_SERIAL_JTAG`). The console VFS writes
//! every `println!` / ESP_LOG line to both. ROM and 2nd-stage bootloader
//! output also goes to both, because the ROM's printf keeps its
//! USB-Serial-JTAG channel when the console is on UART.
//!
//! The secondary console is output-only in ESP-IDF v5.5.1
//! (`esp_vfs_console`: reads go to the primary only), so the two inputs are
//! read separately:
//! * UART0 through the UART driver (2 kB RX and 4 kB TX ring buffers), so a
//!   long line from the probe cannot overflow the 128-byte FIFO while the
//!   main loop is busy, and console output never spins on the FIFO at
//!   115200 baud;
//! * USB-Serial-JTAG through its VFS (`/dev/secondary`, no driver). With no
//!   driver a read returns whatever is in the RX FIFO and never waits.
//!
//! Each port has its own line buffer, so half-lines from the two never mix.
//! With no USB host attached, USB-Serial-JTAG output is dropped. The VFS
//! waits at most 50 ms once, when the FIFO first fills, then drops bytes
//! immediately (`TX_FLUSH_TIMEOUT_US` in usb_serial_jtag_vfs.c).

use esp_idf_svc::sys;
use pacal_fw_logic::console::LineBuffer;

pub struct ConsoleInputs {
    uart: bool,
    usj_fd: i32,
    uart_lines: LineBuffer,
    usj_lines: LineBuffer,
}

impl ConsoleInputs {
    /// Install the UART0 driver and route the console VFS through it; open
    /// the USB-Serial-JTAG input. Call before other tasks start printing.
    pub fn new() -> Self {
        let uart = unsafe {
            let e = sys::uart_driver_install(sys::uart_port_t_UART_NUM_0, 2048, 4096, 0, std::ptr::null_mut(), 0);
            if e == sys::ESP_OK {
                sys::uart_vfs_dev_use_driver(sys::uart_port_t_UART_NUM_0 as _);
            }
            e == sys::ESP_OK
        };
        let usj_fd = unsafe { sys::open(c"/dev/secondary".as_ptr(), sys::O_RDONLY as _) };
        if !uart {
            println!("PACAL ERROR UART0 console driver not installed: UART input disabled");
        }
        if usj_fd < 0 {
            println!("PACAL ERROR USB-Serial-JTAG console input not available");
        }
        Self { uart, usj_fd, uart_lines: LineBuffer::default(), usj_lines: LineBuffer::default() }
    }

    /// Completed lines from both ports (never blocks).
    pub fn poll(&mut self) -> Vec<Result<String, String>> {
        let mut out = Vec::new();
        let mut buf = [0u8; 64];
        if self.uart {
            // At most 1 kB per call.
            for _ in 0..16 {
                let n = unsafe { sys::uart_read_bytes(sys::uart_port_t_UART_NUM_0, buf.as_mut_ptr() as *mut _, buf.len() as u32, 0) };
                if n <= 0 {
                    break;
                }
                out.extend(self.uart_lines.feed(&buf[..n as usize]));
            }
        }
        if self.usj_fd >= 0 {
            // The no-driver VFS read returns one byte per call; the 64-byte
            // RX FIFO is USB flow-controlled, so nothing is lost between polls.
            for _ in 0..256 {
                let n = unsafe { sys::read(self.usj_fd, buf.as_mut_ptr() as *mut _, buf.len()) };
                if n <= 0 {
                    break;
                }
                out.extend(self.usj_lines.feed(&buf[..n as usize]));
            }
        }
        out
    }
}

/// Wait (bounded) until console output queued for UART0 has been sent.
pub fn flush_uart() {
    unsafe {
        if sys::uart_is_driver_installed(sys::uart_port_t_UART_NUM_0) {
            sys::uart_wait_tx_done(sys::uart_port_t_UART_NUM_0, 500);
        }
    }
}

/// Reboot into the ROM serial download mode (as ESP-IDF's USB console does
/// for esptool): RTC_CNTL_OPTION1_REG.FORCE_DOWNLOAD_BOOT, then a software
/// restart. The ROM loader then listens on UART0 and USB-Serial-JTAG. The
/// flag is in the RTC domain and survives the next non-power-on reset, so
/// the host must clear it before resetting: esptool `--after hard-reset`
/// does, `--after watchdog-reset` does not (see the README).
pub fn reboot_to_download_mode() -> ! {
    flush_uart();
    std::thread::sleep(std::time::Duration::from_millis(50)); // USB-Serial-JTAG FIFO
    unsafe {
        // RTC_CNTL_FORCE_DOWNLOAD_BOOT = BIT(0) (soc/esp32s3/register/soc/rtc_cntl_reg.h)
        core::ptr::write_volatile(sys::RTC_CNTL_OPTION1_REG as *mut u32, 1);
        sys::esp_restart();
    }
    #[allow(unreachable_code)]
    loop {}
}
