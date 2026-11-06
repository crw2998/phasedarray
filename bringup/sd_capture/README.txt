Five-second eight-channel WAV save to microSD
============================================

Controller E7 / microphone D2 / ESP32-S3-WROOM-1-N16R8 / ESP-IDF v5.5.1.
This separate application shares the tested capture engine in ../capture/.
That application's original three-second BOOT behavior remains available.

Short BOOT press/release (0.15..1.5 s):
1. Check card detect and mount the card, without formatting anything.
2. Run the existing CC/fault/PSRAM preflight and record five seconds into PSRAM.
3. Stop microphone clocks and power before writing any audio to SD.
4. Write an eight-channel WAV in a new numbered directory; flush and close it.
5. Reopen it and verify its complete header, exact length and PCM CRC32.
6. Save INFO.TXT metadata, publish AUDIO.WAV, unmount and print ARRAY SD DONE.

This is a buffered save after capture. It does not qualify simultaneous
acquisition/SD writing, long recordings, card stall tolerance, or Wi-Fi load.
There is no automatic capture on boot and no automatic card formatting.
The next concurrent SD/Wi-Fi test is a separate application in ../stream/.

Prepare the card on the Mac
---------------------------
The former Raspberry Pi boot partition is FAT; the Linux root partition is
normally ext4, which Finder does not mount. Reformat the whole physical card
to replace both partitions, rather than erasing just the small boot volume.
This deletes ALL existing files and partitions on the selected card.

In Disk Utility:
- View -> Show All Devices.
- Select the physical SD card above its boot volume. Check its capacity.
- Erase: name ARRAY, format MS-DOS (FAT), scheme Master Boot Record.
- Eject when finished. Use FAT32; exFAT/APFS are not enabled by this firmware.

If necessary, explicitly request FAT32 from Terminal (including larger cards):

    diskutil list external
    diskutil info /dev/diskN
    diskutil eraseDisk FAT32 ARRAY MBRFormat /dev/diskN

Replace diskN with the WHOLE external SD card identified by its capacity and
device name. Do not use a partition such as diskNs1 or the Mac's internal disk.
The eraseDisk command erases the entire selected device. After formatting,
Disk Utility/diskutil info should report a FAT32 volume at the card's full size.

Apple whole-device formatting procedure and FAT/MBR settings:
https://support.apple.com/guide/disk-utility/dskutl14079/mac
https://support.apple.com/102465
Raspberry Pi filesystem background:
https://pip-assets.raspberrypi.com/categories/685-whitepapers-app-notes/documents/RP-003610-WP/Making-a-more-resilient-file-system

Build, flash and test
--------------------
With USB disconnected, insert the formatted card into controller J12 and leave
the microphone wiring in the configuration already tested. Reconnect USB.
From an activated ESP-IDF v5.5.1 shell:

    cd ~/projects/phasedarray/bringup/sd_capture
    idf.py set-target esp32s3
    idf.py -p /dev/cu.usbmodem1101 flash monitor

Expected startup:
    ARRAY READY sd_capture_bringup PSRAM=8388608 bytes; power_and_clocks_off

Briefly press and release BOOT. Make a sound during ARRAY BEGIN. Pressing BOOT
during acquisition aborts and invalidates the recording. Allow extra seconds
after capture for saving and verification. Success is the final line:

    ARRAY SD DONE REC00001/AUDIO.WAV frames=240000 pcm_bytes=3840000 crc32=... verified=1; card_unmounted

ARRAY DONE reports the PSRAM capture; ARRAY SD DONE reports the completed SD
save and unmount. An ARRAY ERROR is not a successful save. Wait for ARRAY SD
DONE, then unplug USB before removing the card. Read it on the Mac:

    /Volumes/ARRAY/REC00001/AUDIO.WAV
    /Volumes/ARRAY/REC00001/INFO.TXT

AUDIO.WAV is signed 16-bit little-endian PCM, 48000 Hz, eight raw DMA slots,
240000 frames, 3840044 bytes including its 44-byte WAV header. INFO.TXT is JSON
with capture ID, dimensions, acquisition elapsed time and the verified PCM CRC.
The recorded physical port mapping remains unverified; slots are not labels
for 1A..4B. The files are not normalized or DC-corrected.

Every attempt reserves a fresh RECnnnnn directory, even across resets. Existing
files and folders are never reused. Failed/interrupted attempts can leave an
empty directory or AUDIO.TMP. Only AUDIO.WAV published after verification and
the final ARRAY SD DONE line indicate a completed save. A sudden power loss
can still damage a FAT filesystem; this is not a power-loss-safe recorder.

Serial commands (type then Enter in idf_monitor):
    record_sd       Mount, acquire five seconds, save, verify and unmount.
    save            Save/verify the latest valid PSRAM recording without recapture.
    record 1..5     Existing PSRAM-only capture, without an SD save.
    info            Existing metadata, plus sd_save:true.
    get OFFSET      Existing USB download protocol.
    off             Existing microphone power/clock stop command.

The latest valid recording stays in PSRAM after a save error, so "save" can
retry without recapture. For USB recovery, exit idf_monitor with Control+]
first, then run from the repository root:

    uv run --script bringup/capture/tools/capture.py \
      --port /dev/cu.usbmodem1101 --download-only \
      --board-id M1-M8 --connector multiple --output recordings/sd-test-usb

Do not reset or disconnect power before USB recovery: PSRAM is volatile.

Hardware and implementation
---------------------------
Four-bit SDMMC, 3.3 V, 20 MHz. Verified against the E7 PCB and WROOM symbol:
CLK=GPIO39, CMD=GPIO38, D0=GPIO40, D1=GPIO41, D2=GPIO42, D3=GPIO8.
Card detect=GPIO48, active low. External pullups are already on the board.
No UHS voltage switching. No writes to a raw partition; only new FAT files.
The application uses an 8 KiB main-task stack and a 16 KiB internal DMA-capable
bounce buffer for writes and readback. It yields between file chunks.

ESP-IDF references pinned to v5.5.1:
https://github.com/espressif/esp-idf/blob/v5.5.1/examples/storage/sd_card/sdmmc/main/sd_card_example_main.c
https://docs.espressif.com/projects/esp-idf/en/v5.5.1/esp32s3/api-reference/storage/fatfs.html

Host validation:
    python3 -B -m unittest discover -s bringup/sd_capture/tests -v
    uv run --with pyserial==3.5 python -B -m unittest discover -s bringup/capture/tests -v
    bash firmware/tests/run.sh
    python3 -B bringup/controller/tests/host_check.py

See VALIDATION.txt for the actual target-build evidence and hardware limits.
