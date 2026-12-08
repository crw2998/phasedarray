#include "wav_store.h"
#include "codec.h"
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define FRAME_BYTES 16U
#define RATE 48000U
#define MAX_FRAMES (5U * RATE)

static void put16(uint8_t *p, uint16_t value)
{
    p[0] = value; p[1] = value >> 8;
}

static void put32(uint8_t *p, uint32_t value)
{
    put16(p, value); put16(p + 2, value >> 16);
}

static int write_all(int fd, const void *data, size_t size)
{
    const uint8_t *p = data;
    while (size) {
        ssize_t n = write(fd, p, size);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) {if (n == 0) errno = EIO; return -1;}
        p += n; size -= n;
    }
    return 0;
}

static int read_all(int fd, void *data, size_t size)
{
    uint8_t *p = data;
    while (size) {
        ssize_t n = read(fd, p, size);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) {if (n == 0) errno = EIO; return -1;}
        p += n; size -= n;
    }
    return 0;
}

int wav_store_save(const char *root, const int16_t *pcm, size_t frames,
                   uint32_t capture_id, uint32_t expected_crc, int64_t elapsed_us,
                   void *scratch, size_t scratch_bytes, void (*yield)(void),
                   char folder[9])
{
    if (!root || !pcm || !frames || frames > MAX_FRAMES || !scratch ||
        scratch_bytes < 512 || !folder) {errno = EINVAL; return -1;}
    folder[0] = '\0';
    char directory[128], temporary[144], final[144], metadata[144];
    unsigned index;
    /* An exclusive directory reserves the entire capture namespace, including
     * stale/failed recordings from previous boots. All names work with 8.3 FAT. */
    for (index = 1; index <= 99999; ++index) {
        int n = snprintf(directory, sizeof directory, "%s/REC%05u", root, index);
        if (n < 0 || (size_t)n >= sizeof directory) {errno = ENAMETOOLONG; return -1;}
        if (mkdir(directory, 0777) == 0) break;
        if (errno != EEXIST) return -1;
        if (yield) yield();
    }
    if (index > 99999) {errno = ENOSPC; return -1;}
    snprintf(temporary, sizeof temporary, "%s/AUDIO.TMP", directory);
    snprintf(final, sizeof final, "%s/AUDIO.WAV", directory);
    snprintf(metadata, sizeof metadata, "%s/INFO.TXT", directory);
    int fd = -1;
    bool own_temporary = false, own_metadata = false;
    const size_t bytes = frames * FRAME_BYTES;
    uint8_t header[44] = {0};
    memcpy(header, "RIFF", 4); put32(header + 4, 36 + bytes);
    memcpy(header + 8, "WAVEfmt ", 8); put32(header + 16, 16);
    put16(header + 20, 1); put16(header + 22, 8);
    put32(header + 24, RATE); put32(header + 28, RATE * FRAME_BYTES);
    put16(header + 32, FRAME_BYTES); put16(header + 34, 16);
    memcpy(header + 36, "data", 4); put32(header + 40, bytes);

    fd = open(temporary, O_WRONLY | O_CREAT | O_EXCL, 0666);
    if (fd < 0) goto fail;
    own_temporary = true;
    if (write_all(fd, header, sizeof header)) goto fail;
    for (size_t offset = 0; offset < bytes;) {
        size_t n = bytes - offset;
        if (n > scratch_bytes) n = scratch_bytes;
        /* Internal DMA-capable scratch on ESP; never pass a PSRAM allocation
         * directly into the storage driver. */
        memcpy(scratch, (const uint8_t *)pcm + offset, n);
        if (write_all(fd, scratch, n)) goto fail;
        offset += n;
        if (yield) yield();
    }
    if (fsync(fd)) goto fail;
    int result = close(fd);
    fd = -1;
    if (result) goto fail;

    fd = open(temporary, O_RDONLY);
    if (fd < 0) goto fail;
    struct stat st;
    uint8_t actual_header[44];
    if (fstat(fd, &st)) goto fail;
    if (st.st_size != (off_t)(sizeof header + bytes)) {errno = EIO; goto fail;}
    if (read_all(fd, actual_header, sizeof actual_header)) goto fail;
    if (memcmp(actual_header, header, sizeof header)) {errno = EILSEQ; goto fail;}
    uint32_t crc = 0;
    for (size_t offset = 0; offset < bytes;) {
        size_t n = bytes - offset;
        if (n > scratch_bytes) n = scratch_bytes;
        if (read_all(fd, scratch, n)) goto fail;
        crc = capture_crc32_update(crc, scratch, n);
        offset += n;
        if (yield) yield();
    }
    result = close(fd);
    fd = -1;
    if (result) goto fail;
    if (crc != expected_crc) {errno = EILSEQ; goto fail;}

    char json[512];
    int length = snprintf(json, sizeof json,
        "{\"protocol\":1,\"sample_rate\":48000,\"slots\":8,\"bits\":16,"
        "\"mapping\":\"unverified\",\"capture_id\":%" PRIu32 ",\"frames\":%zu,"
        "\"bytes\":%zu,\"crc32\":%" PRIu32 ",\"elapsed_us\":%" PRId64 ","
        "\"wav_file\":\"AUDIO.WAV\",\"file_bytes\":%zu,\"readback_verified\":true}\n",
        capture_id, frames, bytes, expected_crc, elapsed_us, bytes + sizeof header);
    if (length < 0 || (size_t)length >= sizeof json) {errno = EOVERFLOW; goto fail;}
    fd = open(metadata, O_WRONLY | O_CREAT | O_EXCL, 0666);
    if (fd < 0) goto fail;
    own_metadata = true;
    if (write_all(fd, json, length) || fsync(fd)) goto fail;
    result = close(fd);
    fd = -1;
    if (result) goto fail;
    if (rename(temporary, final)) goto fail;
    snprintf(folder, 9, "REC%05u", index);
    return 0;

fail:;
    int saved_errno = errno;
    if (fd >= 0) close(fd);
    if (own_temporary) unlink(temporary);
    if (own_metadata) unlink(metadata);
    /* Keep the reserved directory, so interrupted/failed attempts cannot be
     * mistaken for an older recording or overwrite one after a reboot. */
    errno = saved_errno;
    return -1;
}
