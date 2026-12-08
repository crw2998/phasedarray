//! Packet header and framing. All integers little-endian.
//!
//! ```text
//! off size field
//!   0   4  magic "PAC1"
//!   4   1  version (1)
//!   5   1  flags (FLAG_*)
//!   6   1  channels (8)
//!   7   1  codec (CODEC_RAW = 0, CODEC_RICE = 1)
//!   8   4  sample_rate (Hz, after decimation)
//!  12   4  boot_id (random per device boot)
//!  16   4  epoch (capture restarts since boot; frame counter restarts at 0)
//!  20   4  frames in this packet
//!  24   8  first_frame (frame index within the epoch, at sample_rate)
//!  32   8  timer_us (device esp_timer when the DMA read holding the last frame returned)
//!  40   8  unix_us (device wall clock at the same instant; valid if FLAG_SYNCED)
//!  48   4  dropped_frames (cumulative frames lost to device ring overflow, this epoch)
//!  52   4  dma_overflows (cumulative PDM DMA overflow restarts since boot)
//!  56   4  payload_len
//!  60   4  payload_crc (CRC-32 of the payload)
//!  64      payload
//! ```
//!
//! Gaps are explicit: a packet whose `first_frame` is larger than the previous
//! packet's end has `FLAG_GAP_BEFORE` set (uplink ring overflow on the device);
//! a DMA overflow stops capture and starts a new `epoch` with `FLAG_EPOCH_START`.

use crate::{codec, crc32::crc32, CHANNELS};

pub const MAGIC: [u8; 4] = *b"PAC1";
pub const VERSION: u8 = 1;
pub const HEADER_LEN: usize = 64;
/// Upper bound on a packet's frames (1 s at 48 kHz), to bound server memory.
pub const MAX_FRAMES: u32 = 48_000;

pub const FLAG_SYNCED: u8 = 1 << 0;
pub const FLAG_GAP_BEFORE: u8 = 1 << 1;
pub const FLAG_EPOCH_START: u8 = 1 << 2;
pub const FLAG_CLIPPED: u8 = 1 << 3;

pub const CODEC_RAW: u8 = 0;
pub const CODEC_RICE: u8 = 1;

#[derive(Clone, Debug, PartialEq, Eq, Default)]
pub struct PacketHeader {
    pub flags: u8,
    pub channels: u8,
    pub codec: u8,
    pub sample_rate: u32,
    pub boot_id: u32,
    pub epoch: u32,
    pub frames: u32,
    pub first_frame: u64,
    pub timer_us: u64,
    pub unix_us: i64,
    pub dropped_frames: u32,
    pub dma_overflows: u32,
    pub payload_len: u32,
    pub payload_crc: u32,
}

#[derive(Debug, PartialEq, Eq, Clone)]
pub enum PacketError {
    Short,
    BadMagic,
    BadVersion(u8),
    BadChannels(u8),
    BadCodec(u8),
    TooManyFrames(u32),
    BadRate(u32),
    Crc,
    Codec(codec::CodecError),
    RawLength,
}

impl core::fmt::Display for PacketError {
    fn fmt(&self, f: &mut core::fmt::Formatter<'_>) -> core::fmt::Result {
        write!(f, "packet: {self:?}")
    }
}
impl std::error::Error for PacketError {}

impl PacketHeader {
    pub fn synced(&self) -> bool {
        self.flags & FLAG_SYNCED != 0
    }

    pub fn write(&self, out: &mut Vec<u8>) {
        out.extend_from_slice(&MAGIC);
        out.push(VERSION);
        out.push(self.flags);
        out.push(self.channels);
        out.push(self.codec);
        out.extend_from_slice(&self.sample_rate.to_le_bytes());
        out.extend_from_slice(&self.boot_id.to_le_bytes());
        out.extend_from_slice(&self.epoch.to_le_bytes());
        out.extend_from_slice(&self.frames.to_le_bytes());
        out.extend_from_slice(&self.first_frame.to_le_bytes());
        out.extend_from_slice(&self.timer_us.to_le_bytes());
        out.extend_from_slice(&self.unix_us.to_le_bytes());
        out.extend_from_slice(&self.dropped_frames.to_le_bytes());
        out.extend_from_slice(&self.dma_overflows.to_le_bytes());
        out.extend_from_slice(&self.payload_len.to_le_bytes());
        out.extend_from_slice(&self.payload_crc.to_le_bytes());
    }

    pub fn parse(b: &[u8]) -> Result<Self, PacketError> {
        if b.len() < HEADER_LEN {
            return Err(PacketError::Short);
        }
        if b[0..4] != MAGIC {
            return Err(PacketError::BadMagic);
        }
        if b[4] != VERSION {
            return Err(PacketError::BadVersion(b[4]));
        }
        let u32_at = |o: usize| u32::from_le_bytes(b[o..o + 4].try_into().unwrap());
        let u64_at = |o: usize| u64::from_le_bytes(b[o..o + 8].try_into().unwrap());
        let h = PacketHeader {
            flags: b[5],
            channels: b[6],
            codec: b[7],
            sample_rate: u32_at(8),
            boot_id: u32_at(12),
            epoch: u32_at(16),
            frames: u32_at(20),
            first_frame: u64_at(24),
            timer_us: u64_at(32),
            unix_us: u64_at(40) as i64,
            dropped_frames: u32_at(48),
            dma_overflows: u32_at(52),
            payload_len: u32_at(56),
            payload_crc: u32_at(60),
        };
        if h.channels as usize != CHANNELS {
            return Err(PacketError::BadChannels(h.channels));
        }
        if h.codec > CODEC_RICE {
            return Err(PacketError::BadCodec(h.codec));
        }
        if h.frames > MAX_FRAMES {
            return Err(PacketError::TooManyFrames(h.frames));
        }
        if !(8_000..=96_000).contains(&h.sample_rate) {
            return Err(PacketError::BadRate(h.sample_rate));
        }
        Ok(h)
    }
}

/// A parsed packet with its decoded samples.
#[derive(Clone, Debug)]
pub struct Packet {
    pub header: PacketHeader,
    /// Interleaved frames, `CHANNELS` samples each.
    pub samples: Vec<i16>,
}

/// Build one packet into `out` from interleaved samples. Uses the Rice codec
/// unless it is not smaller than raw. `scratch` buffers are reused.
pub fn build(
    header: &PacketHeader,
    samples: &[i16],
    out: &mut Vec<u8>,
    payload: &mut Vec<u8>,
    scratch: &mut Vec<i32>,
) {
    let frames = (samples.len() / CHANNELS) as u32;
    payload.clear();
    codec::encode(samples, payload, scratch);
    let mut h = header.clone();
    h.channels = CHANNELS as u8;
    h.frames = frames;
    if payload.len() >= samples.len() * 2 {
        payload.clear();
        for s in samples {
            payload.extend_from_slice(&s.to_le_bytes());
        }
        h.codec = CODEC_RAW;
    } else {
        h.codec = CODEC_RICE;
    }
    h.payload_len = payload.len() as u32;
    h.payload_crc = crc32(payload);
    h.write(out);
    out.extend_from_slice(payload);
}

/// Parse one packet from the front of `b`; returns it and the bytes consumed.
pub fn parse(b: &[u8]) -> Result<(Packet, usize), PacketError> {
    let header = PacketHeader::parse(b)?;
    let end = HEADER_LEN + header.payload_len as usize;
    if b.len() < end {
        return Err(PacketError::Short);
    }
    let payload = &b[HEADER_LEN..end];
    if crc32(payload) != header.payload_crc {
        return Err(PacketError::Crc);
    }
    let frames = header.frames as usize;
    let mut samples = Vec::with_capacity(frames * CHANNELS);
    match header.codec {
        CODEC_RAW => {
            if payload.len() != frames * CHANNELS * 2 {
                return Err(PacketError::RawLength);
            }
            samples.extend(payload.chunks_exact(2).map(|c| i16::from_le_bytes([c[0], c[1]])));
        }
        _ => codec::decode(payload, frames, &mut samples).map_err(PacketError::Codec)?,
    }
    Ok((Packet { header, samples }, end))
}

/// Parse a whole upload body (zero or more concatenated packets).
pub fn parse_all(mut b: &[u8]) -> Result<Vec<Packet>, PacketError> {
    let mut v = Vec::new();
    while !b.is_empty() {
        let (p, used) = parse(b)?;
        v.push(p);
        b = &b[used..];
    }
    Ok(v)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn build_and_parse() {
        let samples: Vec<i16> = (0..2400 * CHANNELS).map(|i| ((i * 37) % 200) as i16 - 100).collect();
        let h = PacketHeader {
            flags: FLAG_SYNCED | FLAG_GAP_BEFORE,
            sample_rate: 24_000,
            boot_id: 0xdead_beef,
            epoch: 2,
            first_frame: 1_000_000_000_123,
            timer_us: 987_654_321,
            unix_us: 1_780_000_000_000_000,
            dropped_frames: 4800,
            dma_overflows: 1,
            ..Default::default()
        };
        let mut body = Vec::new();
        let (mut payload, mut scratch) = (Vec::new(), Vec::new());
        build(&h, &samples, &mut body, &mut payload, &mut scratch);
        build(&h, &samples[..10 * CHANNELS], &mut body, &mut payload, &mut scratch);
        let all = parse_all(&body).unwrap();
        assert_eq!(all.len(), 2);
        assert_eq!(all[0].samples, samples);
        assert_eq!(all[0].header.frames, 2400);
        assert_eq!(all[0].header.unix_us, h.unix_us);
        assert_eq!(all[0].header.first_frame, h.first_frame);
        assert!(all[0].header.synced());
        assert_eq!(all[1].samples.len(), 10 * CHANNELS);
    }

    #[test]
    fn rejects_corruption() {
        let samples = vec![5i16; 100 * CHANNELS];
        let mut body = Vec::new();
        build(&PacketHeader { sample_rate: 24_000, ..Default::default() }, &samples, &mut body, &mut Vec::new(), &mut Vec::new());
        let mut bad = body.clone();
        let last = bad.len() - 1;
        bad[last] ^= 0x40;
        assert_eq!(parse(&bad).unwrap_err(), PacketError::Crc);
        assert_eq!(parse(&body[..30]).unwrap_err(), PacketError::Short);
        let mut bad = body.clone();
        bad[0] = b'X';
        assert_eq!(parse(&bad).unwrap_err(), PacketError::BadMagic);
        let mut bad = body.clone();
        bad[20..24].copy_from_slice(&1_000_000u32.to_le_bytes());
        assert!(matches!(parse(&bad).unwrap_err(), PacketError::TooManyFrames(_)));
    }
}
