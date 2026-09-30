# NFC array localization — research library

This repository preserves the six `review/` plans. The browser, source catalog,
and full-text library described below remain in the separate persistent source
tree at `/mnt/agent/research/nfc-array-localization/`.

Acoustic localization / 3D tracking of nocturnal flight calls with microphone arrays,
plus signal-processing, hardware/sync and adjacent-field literature.

- `review/00-initial-lit-review.md` — original review
- `review/01-expanded-review.md` — section-by-section expansion, verification table (§0),
  quantitative commentary; `[[id]]` tokens cite `library/meta/<id>.json`
- `review/02-array-hardware-and-calibration-plan.md` — manufactured 24-channel PCB
  architecture, digital MEMS and bare-electret variants, clock/ADC calibration and
  requirements for a frame assembled from separated boards
- `review/03-processing-and-camera-plan.md` — direction/celerity estimation,
  atmospheric uncertainty, processing, tracking and exposure-time camera acquisition
- `review/04-turbulence-and-aperture-reassessment.md` — atmospheric evidence, aircraft
  source-size confounding and validation of useful microphone separation
- `review/05-three-hardware-options.md` — current shortlist: FPGA, 16-channel XMOS
  nodes with distributed TDOA expansion, and eight synchronized ESP32-S3 channels
- `library/meta/*.json` — one entry per source (schema in `library/CONTRIBUTING.md`)
- `library/pdfs/` — legally obtained OA / green-OA / preprint PDFs
- `library/files/` — code snapshots, OA HTML/text, datasets descriptions
- `library/text/` — extracted PDF text for full-text search
  (`uv run --with pypdf tools/extract_text.py` after adding PDFs)
- `app/` — stdlib-Python browser; start with `./run.sh` (port 8765, `PORT=` to override)

Built 2026-09-17: 106 sources, 50 PDFs. Expanded 2026-09-18 with two design plans,
manufacturer/weather references and hardware PDFs.

Updated 2026-09-20 with three manufacturing candidates and distributed XMOS timing/range
requirements. The shortlist prioritizes custom PCB manufacture and incorporates the
turbulence reassessment. Counts are live in the app.

The app opens **Three hardware options** under **Review & plans**. All design plans are
also indexed in **Library** and **Full text**. They specify parts and conceptual processing;
microphone coordinates and mechanical assembly are not selected. Numerical performance
targets are unvalidated until the proposed calibration and field programme is completed.
