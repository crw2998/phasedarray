#!/bin/bash
# Reproduce every numeric result and figure of the 2026-10-09 D1 microphone production-file review.
#
#   tools/run_all.sh [WORK_DIR]
#
# Reads only: the supplier package in ../supplier-final, and frozen release inputs elsewhere in the repo.
# Writes only: ../evidence and WORK_DIR (default: a fresh temp dir).  Nothing in the frozen release is modified.
#
# Needs: Python 3.11+ with shapely, numpy, matplotlib, gerbonara, py7zr  (set PY=/path/to/python)
# Optional: official `kicad-cli` 9.0.2 (DRC + re-plot checks), kicad-cli-rs (set KICAD_RS=...) for the netlist export.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REVIEW="$(dirname "$HERE")"
REPO="$(cd "$REVIEW/../.." && pwd)"
EV="$REVIEW/evidence"
PKG="$REVIEW/supplier-final/jlc-production-files-Y3-6756809A.zip"
PY="${PY:-python3}"
WORK="${1:-$(mktemp -d "${TMPDIR:-/tmp}/micreview.XXXXXX")}"
mkdir -p "$WORK" "$EV/figures" "$EV/kicad-drc"
run() { "$PY" -I "$HERE/$1" "${@:2}"; }

echo "== work dir: $WORK"
# ---- 1. unpack (each archive into its own empty directory; member paths are never trusted)
rm -rf "$WORK/pkg" "$WORK/release" "$WORK/jlc-copy" "$WORK/job" "$WORK/ddw"
run unzip_safe.py "$PKG" "$WORK/pkg" > /dev/null
run untar_safe.py "$WORK/pkg/ok/6756809a_y3.tgz" "$WORK/job" > /dev/null
run un7z_safe.py "$WORK/pkg/ok/6756809a_y3.ddw" "$WORK/ddw" > /dev/null
REL="$WORK/release"; OK="$WORK/pkg/ok"; JOB="$WORK/job/6756809a_y3"

run package_manifest.py "$PKG"                                              > "$EV/00-package-manifest.txt"
run zipcmp.py "$REPO/jlcpcb/E4-D1/module/jlc-gerbers.zip" "$WORK/pkg/YG/6756809a_y3.zip" "$REL" "$WORK/jlc-copy" \
    | sed "s#$WORK#WORK#g; s#$REPO/##g"                                     > "$EV/01-release-zip-vs-jlc-stored-copy.txt"
run decode_json.py "$WORK/pkg/YG/4te.json" "$REVIEW/supplier-final/order-4te.utf8.json"  > "$EV/02-order-json-decoded.txt"
run cmdlog_digest.py "$WORK/ddw/log/cmd.log"                                > "$EV/03-jlc-cam-command-log-digest.txt"
cp "$WORK/ddw/log/to.png" "$REVIEW/supplier-final/jlc-cam-screenshot-top-silk-mask.png"
cp "$WORK/ddw/log/bo.png" "$REVIEW/supplier-final/jlc-cam-screenshot-bottom-mask.png"
for f in bl bo bs drl ko qrb qrt sk tl to ts vcut; do cp "$OK/$f" "$REVIEW/supplier-final/ok/$f"; done

# ---- 2. reader validation and data integrity
run load_all_layers.py "$REL" "$OK" "$JOB"                                  > "$EV/04-all-layers-load.txt"
( cd "$REL" && run xcheck_gerbonara.py *.g?? ; cd "$OK" && run xcheck_gerbonara.py tl bl ts bs to bo ko drl sk qrt qrb ) \
                                                                            > "$EV/05-reader-crosscheck-gerbonara.txt"
run supplier_consistency.py "$REL" "$OK" "$JOB" "$WORK/ddw" "$EV/06-supplier-package-consistency.json" > "$EV/06-supplier-package-consistency.txt"

# ---- 3. comparisons
run compare_layers.py "$REL" "$OK" "$JOB" "$EV/07-layer-comparison.json"    > "$EV/07-layer-comparison.txt"
run copper_changes.py "$REL" "$OK" "$JOB" "$EV/08-copper-changes.json"      > "$EV/08-copper-changes.txt"
run net_connectivity.py "$REL" "$OK" "$JOB" "$EV/09-net-connectivity.json"  > "$EV/09-net-connectivity.txt"
run lr_gnd_probe.py "$REL" "$OK" "$JOB"                                     > "$EV/10-lr-gnd-overlap.txt"
run mk1_objects.py "$REL" "$OK" "$JOB"                                      > "$EV/11-mk1-objects.txt"
run port_profile.py "$REL" "$OK" "$JOB" "$EV/12-acoustic-port-profile.json" > "$EV/12-acoustic-port-profile.txt"
run pad_table.py "$REL" "$OK" "$JOB" "$EV/13-pad-table.json"                > "$EV/13-pad-table.txt"
run mech_table.py "$REL" "$OK" "$JOB" "$EV/14-drill-and-mechanics.json"     > "$EV/14-drill-and-mechanics.txt"
run misc_checks.py "$REL" "$OK" "$JOB" "$REPO" "$EV/15-panel-mask-silk-bom.json" > "$EV/15-panel-mask-silk-bom.txt"
run figures.py "$REL" "$OK" "$JOB" "$EV/figures"                            > /dev/null

# ---- 4. schematic intent (optional: kicad-rs)
if [ -n "${KICAD_RS:-}" ] && [ -x "$KICAD_RS" ]; then
  "$KICAD_RS" sch export netlist -o "$WORK/mic-module.net" "$REPO/cad/native/module/mic-module.kicad_sch" > /dev/null
  "$KICAD_RS" sch export netlist -o "$WORK/mic-controller.net" "$REPO/cad/native/controller/mic-controller.kicad_sch" > /dev/null
  "$PY" -I "$HERE/lr_intent.py" "$WORK/mic-module.net" "$WORK/mic-controller.net" "$REPO/cad/kicad9-pcb/controller-E7/mic-controller.kicad_pcb" > "$EV/16-lr-net-intent.txt"
fi

# ---- 5. official KiCad checks on scratch copies (optional)
if command -v kicad-cli > /dev/null; then
  K="$WORK/kicad/cad/kicad9-pcb"; rm -rf "$WORK/kicad"; mkdir -p "$K" "$WORK/replot"
  cp -r "$REPO/cad/kicad9-pcb/module" "$K/module"; cp -r "$REPO/cad/footprints" "$WORK/kicad/cad/footprints"; cp -r "$REPO/cad/symbols" "$WORK/kicad/cad/symbols"
  drc() { ( cd "$1" && kicad-cli pcb drc --all-track-errors --severity-all --format json -o "$2" mic-module.kicad_pcb > /dev/null 2>&1 ); }
  drc "$K/module" "$EV/kicad-drc/released-board.json"
  for v in A B C; do cp -r "$K/module" "$K/variant$v"; done
  "$PY" -I "$HERE/drc_blindness_variants.py" "$K/module/mic-module.kicad_pcb" "$K/variantA/mic-module.kicad_pcb" "$K/variantB/mic-module.kicad_pcb" "$K/variantC/mic-module.kicad_pcb" > /dev/null
  drc "$K/variantA" "$EV/kicad-drc/variant-A-radial-stub-into-ring.json"
  drc "$K/variantC" "$EV/kicad-drc/variant-C-ring-as-filled-polygon.json"
  for rc in 1.00 1.04 1.06 1.08 1.10 1.14 1.20 1.28 1.30; do
    cp -r "$K/module" "$K/probe_$rc"
    "$PY" -I "$HERE/drc_probe_variants.py" "$K/module/mic-module.kicad_pcb" "$K/probe_$rc/mic-module.kicad_pcb" "$rc"
    drc "$K/probe_$rc" "$EV/kicad-drc/probe-centreline-R$rc.json"
  done
  "$PY" -I "$HERE/drc_summary.py" "$EV/kicad-drc" > "$EV/17-kicad-drc-blind-spot.txt"
  ( cd "$K/module" && kicad-cli pcb export gerbers --layers "F.Cu,B.Cu,F.Mask,B.Mask,F.Paste,B.Paste,F.SilkS,B.SilkS,Edge.Cuts" --no-protel-ext -o "$WORK/replot/" mic-module.kicad_pcb > /dev/null 2>&1 \
      && kicad-cli pcb export drill --format excellon --excellon-separate-th --excellon-units mm -o "$WORK/replot/" mic-module.kicad_pcb > /dev/null 2>&1 )
  run replot_compare.py "$REL" "$WORK/replot"                               > "$EV/18-kicad-replot-vs-release.txt"
fi
echo "== evidence written to $EV"
