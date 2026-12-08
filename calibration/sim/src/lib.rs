//! Phased-array calibration simulator: acoustic synthesis ([`synth`]), the
//! firmware's packetiser ([`device`]), offline evaluation ([`eval`]) and the
//! Returns mode's motion analysis on moving sources ([`motion`]).
pub mod device;
pub mod eval;
pub mod motion;
pub mod synth;
