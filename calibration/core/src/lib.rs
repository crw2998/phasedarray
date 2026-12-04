//! Acoustic self-calibration for the 8-microphone phased array.
//!
//! Data flow: stream audio -> [`pipeline::analyze`] (matched-filter detection,
//! [`tdoa`] GCC-PHAT arrivals) -> [`direction::estimate`] (hemisphere posterior
//! per call) -> [`solver::solve`] (joint mic positions, channel delays and
//! source positions) -> [`coverage::assess`] (is the sample good?) ->
//! [`report`].

pub mod coverage;
// Dataset screen: randomized bird-like calls, labels from reference chirps, storage.
pub mod dataset;
pub mod direction;
pub mod dsp;
pub mod geofit;
pub mod geometry;
pub mod linalg;
// Returns mode's Motion view: early vs late part of one call.
pub mod motion;
pub mod pipeline;
pub mod report;
// Returns mode (single-chirp echogram / correlogram / SRP views).
pub mod returns;
pub mod session;
pub mod signals;
pub mod solver;
pub mod tdoa;
pub mod timebase;

pub use pacal_proto::CHANNELS;
