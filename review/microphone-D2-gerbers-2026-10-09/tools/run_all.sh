#!/bin/bash
# Reproduce the 2026-10-09 review of the D2 microphone Gerbers.
#
#   tools/run_all.sh [WORK_DIR]
#
# Reads only: jlcpcb/module-D2, jlcpcb/E4-D1/module/jlc-gerbers.zip and the D2 CAD sources.
# Writes only: ../evidence and WORK_DIR.  Nothing in the D1 or D2 release is modified.
#
# Needs: Python 3.11+ with shapely, numpy, matplotlib, gerbonara (set PY=/path/to/python).
# Optional: official `kicad-cli` 9.0.2 and system `python3` with pcbnew (re-plot, DRC, refill checks),
#           kicad-cli-rs (set KICAD_RS=...) for the schematic netlist.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REVIEW="$(dirname "$HERE")"
REPO="$(cd "$REVIEW/../.." && pwd)"
D1TOOLS="$REPO/review/microphone-production-2026-10-09/tools"
EV="$REVIEW/evidence"
PY="${PY:-python3}"
WORK="${1:-$(mktemp -d "${TMPDIR:-/tmp}/micd2review.XXXXXX")}"
mkdir -p "$WORK" "$EV/figures" "$EV/kicad-drc"
run() { "$PY" -I -B "$HERE/$1" "${@:2}"; }
D1="$WORK/d1zip"; D2="$WORK/d2zip"
rm -rf "$D1" "$D2"
"$PY" -I -B "$D1TOOLS/unzip_safe.py" "$REPO/jlcpcb/E4-D1/module/jlc-gerbers.zip" "$D1" > /dev/null
"$PY" -I -B "$D1TOOLS/unzip_safe.py" "$REPO/jlcpcb/module-D2/mic-module-D2-gerbers.zip" "$D2" > /dev/null

run package_check.py "$REPO" "$D1" "$D2"                                  > "$EV/00-package-and-unchanged-files.txt"
run connectivity_audit.py "$D2" "$EV/01-connectivity-D2.json" "D2 release Gerbers" > "$EV/01-connectivity-D2.txt"
run connectivity_audit.py "$D1" "$WORK/conn-D1.json" "D1 release Gerbers (control)" > "$EV/01-connectivity-D1-control.txt"
run net_clearances.py "$D2" "$EV/02-net-clearances-D2.json" "D2 release Gerbers" > "$EV/02-net-clearances-D2.txt"
run net_clearances.py "$D1" "$WORK/clr-D1.json" "D1 release Gerbers (control)" > "$EV/02-net-clearances-D1-control.txt"
run lr_neighbourhood.py "$D2"                                              > "$EV/03-lr-neighbourhood-D2.txt"
run fcu_d1_vs_d2.py "$D1" "$D2" "$EV/04-top-copper-D1-vs-D2.json"          > "$EV/04-top-copper-D1-vs-D2.txt"
run narrow_copper.py "$D1" "$D2"                                           > "$EV/08-narrow-copper.txt"
run cpl_vs_board.py "$REPO"                                                > "$EV/09-bom-cpl-vs-board.txt"
( cd "$D2" && "$PY" -I -B "$D1TOOLS/xcheck_gerbonara.py" *.g?? )              > "$EV/10-reader-crosscheck-gerbonara.txt"
run notches_and_compensation.py "$D2"                                      > "$EV/11-notches-and-jlc-compensation.txt"
run dump_lr_and_mk1.py "$D2"                                               > "$EV/13-lr-objects-and-mk1-pads-D2.txt"
run figures_d2.py "$D1" "$D2" "$EV/figures"                                > /dev/null
if [ -f "$REPO/jlcpcb/module-D2-upload/mic-module-D2-upload.zip" ]; then
  UPZ="$WORK/upzip"; rm -rf "$UPZ"
  "$PY" -I -B "$D1TOOLS/unzip_safe.py" "$REPO/jlcpcb/module-D2-upload/mic-module-D2-upload.zip" "$UPZ" > /dev/null
  { run upload_archive_check.py "$REPO"; echo; echo "Connectivity audit on the files extracted from the upload archive:"
    run connectivity_audit.py "$UPZ" "$WORK/conn-upload.json" "upload archive" | sed -n '1,2p;13p;23,24p' | sed 's/^/   /'; } > "$EV/14-upload-archive-check.txt"
fi

if [ -n "${KICAD_RS:-}" ] && [ -x "$KICAD_RS" ]; then
  "$KICAD_RS" sch export netlist -o "$WORK/mic-module-D2.net" "$REPO/cad/native/module-D2/mic-module.kicad_sch" > /dev/null
  run netlist_vs_gerber.py "$WORK/mic-module-D2.net" "$D2"                 > "$EV/06-schematic-netlist-vs-gerber-nets.txt"
fi

if command -v kicad-cli > /dev/null; then
  K="$WORK/kicad/cad/kicad9-pcb"; rm -rf "$WORK/kicad" "$WORK/replot" "$WORK/replot-refill"
  mkdir -p "$K" "$WORK/replot" "$WORK/replot-refill"
  cp -r "$REPO/cad/kicad9-pcb/module-D2" "$K/module-D2"; cp -r "$REPO/cad/footprints" "$WORK/kicad/cad/footprints"
  ( cd "$K/module-D2" && kicad-cli pcb export gerbers --layers "F.Cu,B.Cu,F.Mask,B.Mask,F.Paste,B.Paste,F.SilkS,B.SilkS,Edge.Cuts" -o "$WORK/replot/" mic-module.kicad_pcb > /dev/null 2>&1 \
      && kicad-cli pcb export drill --format excellon --excellon-separate-th --excellon-units mm -o "$WORK/replot/" mic-module.kicad_pcb > /dev/null 2>&1 )
  run replot_compare_d2.py "$D2" "$WORK/replot"                            > "$EV/05-kicad-replot-vs-release.txt"
  drc() { ( cd "$1" && kicad-cli pcb drc --all-track-errors --severity-all --format json -o "$2" mic-module.kicad_pcb > /dev/null 2>&1 ); }
  probe_rule() { printf '%s\n' '(rule "PROBE LR to GND spacing readback"' "  (condition \"A.NetName == 'Net-(J1-LR)' && B.NetName == 'GND'\")" '  (constraint clearance (min 0.32mm)))' >> "$1/mic-module.kicad_dru"; }
  drc "$K/module-D2" "$EV/kicad-drc/d2-board.json"
  cp -r "$K/module-D2" "$K/d2-poly"
  run d2_drc_variants.py "$K/module-D2/mic-module.kicad_pcb" "$K/d2-poly/mic-module.kicad_pcb" > /dev/null
  drc "$K/d2-poly" "$EV/kicad-drc/d2-ring-as-filled-polygon.json"
  cp -r "$K/d2-poly" "$K/d2-poly-probe"; probe_rule "$K/d2-poly-probe"
  drc "$K/d2-poly-probe" "$EV/kicad-drc/d2-ring-as-filled-polygon-probe-0.32mm.json"
  cp -r "$K/module-D2" "$K/d2-probe"; probe_rule "$K/d2-probe"
  drc "$K/d2-probe" "$EV/kicad-drc/d2-board-probe-0.32mm.json"
  run drc_summary_d2.py "$EV/kicad-drc"                                    > "$EV/12-kicad-drc-summary.txt"
  if python3 -c "import pcbnew" 2> /dev/null; then
    cp -r "$K/module-D2" "$K/d2-refill"
    python3 "$HERE/refill_scratch.py" "$K/d2-refill/mic-module.kicad_pcb" > /dev/null
    ( cd "$K/d2-refill" && kicad-cli pcb export gerbers --layers "F.Cu,B.Cu" -o "$WORK/replot-refill/" mic-module.kicad_pcb > /dev/null 2>&1 )
    run refill_compare.py "$D2" "$WORK/replot-refill"                      > "$EV/07-zone-refill-check.txt"
  fi
fi
echo "== evidence written to $EV (work dir $WORK)"
