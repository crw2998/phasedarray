# Reproducing and reviewing A1

The saved `hardware/cal-source-a1.kicad_pcb` is the reviewed placement and routing authority. The saved hierarchy is the electrical authority. The authoring generator regenerates schematics with new UUIDs; it does not recreate the final interactive routing. Work in a copy before regenerating, and compare the complete netlist before relinking. Do not run board initialization over the final board.

## Tool revision and build

kicad-rs was pulled on its existing `fix-pcbr-friction-findings` branch. The starting commit was `f32b7fd7e2abf38bb9a7720eb4abd49df939107d`; the pulled and built commit is `28fdf4a9fad7a58cd9eec52594b1e2b85a46698a`. No kicad-rs source modifications were needed. The exact successful build was:

```sh
cd /root/workspace/kicad-rs
CARGO_TARGET_DIR=/root/workspace/kicad-rs-target \
CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 \
/root/.cargo/bin/cargo build -p pcbr -p pcbui -p kicad-cli-rs -j1
```

The build log is `review/kicad-rs-build.log`. The standalone schematic authoring crate is `generator/Cargo.toml`; its path dependencies currently point to that workspace checkout. Its first argument is the output directory, so generate into a scratch directory instead of overwriting the saved hierarchy. `generator/placement.json` records the final footprint origins and rotations; bottom-side parts are BT1, Q1, U2 and C3. `finish_footprints.py` and `finish_silk.py` record the deliberate instance corrections. `manual_copper.py`, `route_inner.py` and `stitch_supply.py` are routing helpers, not a single-command replay of the final board.

## Electrical and geometric checks

From the calibration-device directory, with the built executables on PATH:

```sh
kicad-cli-rs sch export netlist --format kicadsexpr \
  --output hardware/cal-source-a1.net hardware/cal-source-a1.kicad_sch
kicad-cli-rs sch erc --format json --severity-all \
  --output review/erc-rs.json hardware/cal-source-a1.kicad_sch
pcbr netcheck --board hardware/cal-source-a1.kicad_pcb \
  --net hardware/cal-source-a1.net --json > review/netcheck.json
pcbr drc --board hardware/cal-source-a1.kicad_pcb --json > review/drc-rs.json
pcbr status --board hardware/cal-source-a1.kicad_pcb --json > review/status.json
python3 generator/verify_net_intent.py
python3 generator/bom.py
python3 generator/analytical_budget.py
```

The saved board already contains the final pours. Refill after any copper or rule change before judging connectivity; a new fill changes the authoritative board and requires another DRC and hash. `generator/relink_schematic.py` verifies references and footprint IDs before writing schematic instance paths; its guarded write preserves every non-link board node. The final relink report covers all 50 footprints.

## Independent KiCad 9 checks

The source uses the current kicad-rs/KiCad development format. `python3 generator/convert_native9.py` creates a disposable `review/native9/` copy for installed KiCad 9.0.2. It invokes the branch's board downgrade helper, preserves the layer IDs and global via tenting, removes unsupported format-only fields, and checks all physical pad/track/via/zone geometry against the source. It also translates schematic property hiding, global power flags, newer instance fields and `body_style` to the KiCad 9 equivalents. Symbol libraries use version 20241209; schematics use 20250114. Never substitute a header-only version edit: KiCad 9 can otherwise silently omit child components.

```sh
kicad-cli pcb drc --format json --output review/drc-native.json \
  review/native9/cal-source-a1.kicad_pcb
kicad-cli sch erc --format json --output review/erc-native.json \
  review/native9/cal-source-a1.kicad_sch
kicad-cli sch export netlist --format kicadsexpr \
  --output review/native9/native.net review/native9/cal-source-a1.kicad_sch
python3 generator/verify_native_netlist.py
```

Use the installed stock KiCad symbol/footprint library tables for the independent comparison. The recorded checks use `XDG_CONFIG_HOME=review/check-config` with those tables. Warnings comparing deliberately modified cached/instance library items remain visible. The native netlist comparison requires 50 components and 150 nodes before it compares all 55 net partitions; an empty export cannot pass. Copper conversion equivalence includes drilled/custom pad geometry and complete filled-zone polygons.

## Manufacturing boundary

This is a complete prototype CAD candidate, not a qualified product or submitted fabrication package. The BOM lists actual selections without reserved stock or an assembly-house inventory match. Firmware, host sender, coin-cell current/droop tests, piezo stability, speech intelligibility, full-band acoustic range and case qualification remain open. Preserve ENIG at the battery contact, no paste on its central negative pressure pad, the all-layer antenna exclusion, and the tented 0.20 mm drill under C16. Full details are in the README and sources/footprints document.
