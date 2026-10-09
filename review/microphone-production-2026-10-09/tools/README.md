# Tools for the 2026-10-09 D1 microphone production-file review

`run_all.sh` regenerates everything under `../evidence/` from the supplier ZIP in `../supplier-final/` and the frozen release inputs in the repository. It writes only to `../evidence/`, to three convenience copies in `../supplier-final/`, and to a scratch work directory. It does not modify any release input.

```sh
uv venv /root/.venvs/micreview
VIRTUAL_ENV=/root/.venvs/micreview uv pip install shapely numpy matplotlib gerbonara py7zr
PY=/root/.venvs/micreview/bin/python KICAD_RS=/root/workspace/kicad-rs/target/debug/kicad-cli-rs ./run_all.sh /root/micreview-work
```

Versions used: Python 3.13, shapely 2.2.0 (GEOS 3.14.1), numpy 2.5.3, matplotlib 3.11.2, gerbonara 1.6.3, py7zr; official KiCad 9.0.2+dfsg-1 (Debian trixie package) for the DRC and re-plot steps; kicad-rs `f454586` for the schematic netlist export. The KiCad and kicad-rs steps are skipped when the tools are absent.

| Script | Purpose |
|---|---|
| `camgeo.py` | Readers written from the format specifications: RS-274X with macros, regions, arcs, polarity and X2 net attributes; ODB++ `features` with user symbols; KiCad Excellon. All return shapely geometry in mm. Unsupported or image-altering statements raise. |
| `layers.py` | Puts every representation of a layer into one unit frame |
| `unzip_safe.py`, `untar_safe.py`, `un7z_safe.py` | Extraction that never trusts member paths. The `.ddw` uses absolute member names. |
| `package_manifest.py`, `zipcmp.py`, `decode_json.py`, `cmdlog_digest.py` | Package inventory, byte comparison with the release ZIP, the GB18030 order JSON, the CAM operator log |
| `load_all_layers.py`, `xcheck_gerbonara.py`, `supplier_consistency.py`, `replot_compare.py` | Reader validation and chain of custody |
| `compare_layers.py`, `copper_changes.py`, `pad_table.py`, `mech_table.py`, `port_profile.py`, `misc_checks.py` | Release versus JLC final, layer by layer and feature by feature |
| `net_connectivity.py`, `lr_gnd_probe.py`, `mk1_objects.py`, `lr_intent.py` | Copper connectivity per net from geometry alone, and the LR to GND short |
| `drc_blindness_variants.py`, `drc_probe_variants.py`, `drc_summary.py` | Scratch-copy experiments showing what KiCad's DRC measures at MK1 pad 5 |
| `figures.py` | The PNG figures |

`net_connectivity.py` is worth running on any future module release before upload. It takes pad-to-net assignments from the X2 attributes in the Gerbers and derives connectivity from painted copper and plated holes only, so it does not share a DRC engine's view of pad shapes.
