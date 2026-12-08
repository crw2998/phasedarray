#pragma once
#include <stddef.h>
#include <stdint.h>

/* Save little-endian, eight-channel 48 kHz PCM into a new RECnnnnn folder.
 * Returns 0 only after closing/reopening/verifying the WAV and saving metadata.
 * On failure returns -1 with errno, and never publishes a new AUDIO.WAV.
 * Caller owns scratch (at least 512 bytes); yield may be NULL. */
int wav_store_save(const char *root, const int16_t *pcm, size_t frames,
                   uint32_t capture_id, uint32_t expected_crc, int64_t elapsed_us,
                   void *scratch, size_t scratch_bytes, void (*yield)(void),
                   char folder[9]);
