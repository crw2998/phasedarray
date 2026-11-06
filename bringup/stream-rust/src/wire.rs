//! Fixed on-card/on-wire audio dimensions shared with the existing receiver.
pub const RATE: u32 = 48_000;
pub const CHANNELS: usize = 8;
pub const FRAME_BYTES: usize = CHANNELS * 2;
pub const BYTES_PER_SECOND: u32 = RATE * FRAME_BYTES as u32;
pub const WAV_HEADER_BYTES: usize = 44;

/// Canonical 16-bit little-endian interleaved PCM header.
/// The application limits payloads to 300 seconds, below the RIFF size limit.
pub fn wav_header(payload: u32) -> [u8; WAV_HEADER_BYTES] {
    let mut header = [0; WAV_HEADER_BYTES];
    header[0..4].copy_from_slice(b"RIFF");
    header[4..8].copy_from_slice(
        &payload
            .checked_add(36)
            .expect("RIFF size overflow")
            .to_le_bytes(),
    );
    header[8..16].copy_from_slice(b"WAVEfmt ");
    header[16..20].copy_from_slice(&16u32.to_le_bytes());
    header[20..22].copy_from_slice(&1u16.to_le_bytes());
    header[22..24].copy_from_slice(&(CHANNELS as u16).to_le_bytes());
    header[24..28].copy_from_slice(&RATE.to_le_bytes());
    header[28..32].copy_from_slice(&BYTES_PER_SECOND.to_le_bytes());
    header[32..34].copy_from_slice(&(FRAME_BYTES as u16).to_le_bytes());
    header[34..36].copy_from_slice(&16u16.to_le_bytes());
    header[36..40].copy_from_slice(b"data");
    header[40..44].copy_from_slice(&payload.to_le_bytes());
    header
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn header_matches_fixed_independent_five_second_wav_fixture() {
        // Python's struct.pack('<4sI4s4sIHHIIHH4sI', ...) canonical encoding.
        let expected: [u8; 44] = [
            82, 73, 70, 70, 36, 152, 58, 0, 87, 65, 86, 69, 102, 109, 116, 32, 16, 0, 0, 0, 1, 0,
            8, 0, 128, 187, 0, 0, 0, 184, 11, 0, 16, 0, 16, 0, 100, 97, 116, 97, 0, 152, 58, 0,
        ];
        assert_eq!(wav_header(3_840_000), expected);
        assert_eq!(BYTES_PER_SECOND, 768_000);
    }

    #[test]
    fn crc_accumulation_matches_standard_vector_across_block_boundaries() {
        assert_eq!(crc32fast::hash(b"123456789"), 0xcbf43926);
        let mut crc = crc32fast::Hasher::new();
        crc.update(b"1234");
        crc.update(b"56789");
        assert_eq!(crc.finalize(), 0xcbf43926);
    }
}
