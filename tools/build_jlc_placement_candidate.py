#!/usr/bin/env python3
"""Build and audit a gated JLC placement candidate without changing release CPLs.

The final handoff CPL files are retained as the historical raw KiCad exports.
This tool emits separate candidate CPLs from documented supplier-package
numbered-pad mappings, checks the mapping against the board, and marks the
candidate blocked until JLC's current DFM preview verifies every sensitive
pin-1 orientation.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path
import zipfile

import audit_board


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "review/jlc-placement/supplier-mappings.json"
OUT = ROOT / "review/jlc-placement/candidate"
BOARDS = {
    "controller": {
        "board": ROOT / "cad/kicad9-pcb/controller-E4/mic-controller.kicad_pcb",
        "bom": ROOT / "jlcpcb/E4-D1/controller/jlc-smt-bom.csv",
        "bom_delimiter": ",",
        "bom_ref": "Designator",
        "bom_code": "LCSC Part #",
        "bom_footprint": "Footprint",
        "raw_cpl": ROOT / "jlcpcb/E4-D1/controller/jlc-smt-cpl.csv",
        "raw_bom": ROOT / "jlcpcb/E4-D1/controller/jlc-smt-bom.csv",
    },
    "module": {
        "board": ROOT / "cad/kicad9-pcb/module/mic-module.kicad_pcb",
        "bom": ROOT / "jlcpcb/E4-D1/module/jlc-smt-bom.csv",
        "bom_delimiter": ",",
        "bom_ref": "Designator",
        "bom_code": "LCSC Part #",
        "bom_footprint": "Footprint",
        "raw_cpl": ROOT / "jlcpcb/E4-D1/module/jlc-smt-cpl.csv",
        "raw_bom": ROOT / "jlcpcb/E4-D1/module/jlc-smt-bom.csv",
    },
}
ZIP_PATH = ROOT / "review/jlc-placement/JLC-placement-candidate-BLOCKED.zip"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ref_for(footprint) -> str:
    return next((p[2] for p in audit_board.children(footprint, "property")
                 if len(p) > 2 and p[1] == "Reference"), "")


def footprint_map(board):
    return {ref_for(fp): fp for fp in audit_board.children(board, "footprint")
            if ref_for(fp)}


def rotate_kicad(x: float, y: float, degrees: float) -> tuple[float, float]:
    """Apply KiCad's positive angle convention in board coordinates (+Y down)."""
    radians = math.radians(degrees)
    return (x * math.cos(radians) + y * math.sin(radians),
            -x * math.sin(radians) + y * math.cos(radians))


def read_bom(cfg):
    with cfg["bom"].open(newline="") as f:
        rows = list(csv.DictReader(f, delimiter=cfg["bom_delimiter"]))
    return {r[cfg["bom_ref"]]: r for r in rows}


def cad_local_pads(fp):
    pads = {}
    for pad in audit_board.children(fp, "pad"):
        if len(pad) < 3 or not pad[1] or pad[2] not in ("smd", "thru_hole"):
            continue
        at = audit_board.child(pad, "at")
        if len(at) >= 3:
            pads.setdefault(str(pad[1]), []).append((float(at[1]), float(at[2])))
    return pads


def fit_check(mapping, fp):
    """Re-fit the recorded numbered pads and reject stale or wrong mappings."""
    if not mapping.get("matched_pins"):
        return None
    source_pads = mapping["supplier_pad_local_mm"]
    cad_pads = cad_local_pads(fp)
    points = []
    for pin in mapping["matched_pins"]:
        pin = str(pin)
        if pin not in source_pads or pin not in cad_pads:
            raise ValueError(f"{mapping['ref']}: matched pin {pin} missing from source or CAD")
        if len(cad_pads[pin]) != 1:
            raise ValueError(f"{mapping['ref']}: matched CAD pin {pin} is not unique")
        sx, sy = rotate_kicad(*source_pads[pin], mapping["supplier_to_CAD_local_rotation_deg"])
        cx, cy = cad_pads[pin][0]
        points.append((cx - sx, cy - sy))
    tx = sum(x for x, _ in points) / len(points)
    ty = sum(y for _, y in points) / len(points)
    errors = []
    rotation = mapping["supplier_to_CAD_local_rotation_deg"]
    for pin in mapping["matched_pins"]:
        pin = str(pin)
        sx, sy = rotate_kicad(*source_pads[pin], rotation)
        cx, cy = cad_pads[pin][0]
        errors.append(math.hypot(cx - sx - tx, cy - sy - ty))
    rms = math.sqrt(sum(e * e for e in errors) / len(errors))
    expected = mapping["fit_translation_local_mm"]
    if max(abs(tx - expected[0]), abs(ty - expected[1])) > 0.001:
        raise ValueError(f"{mapping['ref']}: fit translation changed: {(tx, ty)} vs {expected}")
    if abs(rms - mapping["fit_rms_mm"]) > 0.001:
        raise ValueError(f"{mapping['ref']}: fit RMS changed: {rms} vs {mapping['fit_rms_mm']}")
    return {"matched_pins": len(errors), "fit_translation_local_mm": [tx, ty],
            "fit_rms_mm": rms}


def num(value: str) -> float:
    return float(value.removesuffix("mm"))


def fmt(value: float) -> str:
    if abs(value) < 0.0000005:
        value = 0.0
    return f"{value:.6f}".rstrip("0").rstrip(".")


def require_known_nonpolar_passive(ref, fp, item, cfg):
    """Only allow the known two-pad MLCC/resistor classes through unmapped."""
    footprint = item[cfg["bom_footprint"]]
    if not (footprint.startswith("Capacitor_SMD:C_")
            or footprint.startswith("Resistor_SMD:R_")):
        raise ValueError(f"{ref}: no supplier mapping and not an approved passive footprint")
    pads = audit_board.children(fp, "pad")
    if len(pads) != 2 or any(len(p) < 3 or p[2] != "smd" for p in pads):
        raise ValueError(f"{ref}: passive is not a two-pad SMD footprint")
    mpn = item.get("Manufacturer Part Number", "").lower()
    if any(term in mpn for term in ("tantalum", "electrolytic", "polymer")):
        raise ValueError(f"{ref}: polarized capacitor requires a supplier mapping")


def validate_mapping_identity(ref, entry, fp, item, cfg):
    actual_code = item[cfg["bom_code"]]
    actual_footprint = item[cfg["bom_footprint"]]
    if actual_code != entry["supplier_code"]:
        raise ValueError(f"{ref}: supplier code changed ({actual_code} != {entry['supplier_code']})")
    if actual_footprint != entry["cad_footprint"]:
        raise ValueError(f"{ref}: footprint changed ({actual_footprint} != {entry['cad_footprint']})")
    if fp[1] != entry["cad_footprint"]:
        raise ValueError(f"{ref}: CAD library footprint changed ({fp[1]} != {entry['cad_footprint']})")


def pin1_check_rows(name, placements, mapping_by_ref, fp_map):
    rows = []
    for placement in placements:
        ref = placement["ref"]
        entry = mapping_by_ref.get(ref)
        if not entry or entry.get("pin1_preview_status", "").startswith("not_polar"):
            continue
        fp = fp_map[ref]
        at = audit_board.child(fp, "at")
        ox, oy = float(at[1]), float(at[2])
        cad_rotation = float(at[3]) if len(at) > 3 else 0.0
        candidate = placement["candidate_cpl"]
        candidate_origin = (num(candidate["Mid X"]), -num(candidate["Mid Y"]))
        candidate_rotation = num(candidate["Rotation"])
        labels = entry.get("pin1_labels", ["1"])
        cad_pads = cad_local_pads(fp)
        for label in labels:
            label = str(label)
            if label not in cad_pads or len(cad_pads[label]) != 1:
                raise ValueError(f"{name}/{ref}: expected CAD pin-1 label {label} is not unique")
            supplier_label = entry.get("supplier_pad_aliases", {}).get(label, label)
            if supplier_label not in entry["supplier_pad_local_mm"]:
                raise ValueError(f"{name}/{ref}: supplier pin-1 label {label} is missing")
            cx, cy = rotate_kicad(*cad_pads[label][0], cad_rotation)
            expected_x, expected_y = ox + cx, oy + cy
            sx, sy = rotate_kicad(*entry["supplier_pad_local_mm"][supplier_label], candidate_rotation)
            mapped_x, mapped_y = candidate_origin[0] + sx, candidate_origin[1] + sy
            rows.append({
                "Board": name, "Designator": ref, "LCSC Part #": entry["supplier_code"],
                "CAD footprint": entry["cad_footprint"], "Expected CAD pin": label,
                "Candidate Rotation": fmt(candidate_rotation),
                "Expected CAD pin X mm": fmt(expected_x), "Expected CAD pin Y mm": fmt(expected_y),
                "Mapped supplier pin X mm": fmt(mapped_x), "Mapped supplier pin Y mm": fmt(mapped_y),
                "Pad-center residual mm": fmt(math.hypot(mapped_x-expected_x, mapped_y-expected_y)),
                "Check status": "numbered-pad geometry only; not JLC preview approval",
                "Release gate": "pending fresh JLC placement preview and pin-1 visual check",
            })
    return rows


def build_board(name, cfg, mapping_by_ref):
    board = audit_board.parse(cfg["board"])
    fps = footprint_map(board)
    bom = read_bom(cfg)
    raw_rows = list(csv.DictReader(cfg["raw_cpl"].open(newline="")))
    raw_by_ref = {row["Designator"]: row for row in raw_rows}
    if len(raw_rows) != len(raw_by_ref):
        raise ValueError(f"{name}: duplicate refs in raw CPL")
    if set(raw_by_ref) != set(bom):
        raise ValueError(f"{name}: BOM/CPL membership differs: "
                         f"BOM-only={sorted(set(bom)-set(raw_by_ref))}, "
                         f"CPL-only={sorted(set(raw_by_ref)-set(bom))}")

    rows = []
    per_ref = []
    for raw in raw_rows:
        ref = raw["Designator"]
        if ref not in fps or ref not in bom:
            raise ValueError(f"{name}/{ref}: missing source footprint or BOM")
        fp = fps[ref]
        item = bom[ref]
        entry = mapping_by_ref.get(ref)
        if fp[1] != item[cfg["bom_footprint"]]:
            raise ValueError(f"{name}/{ref}: BOM/CAD footprint identity changed "
                             f"({item[cfg['bom_footprint']]} != {fp[1]})")
        at = audit_board.child(fp, "at")
        cad_x, cad_y = float(at[1]), float(at[2])
        cad_rotation = float(at[3]) if len(at) > 3 else 0.0
        raw_x, raw_y, raw_rotation = num(raw["Mid X"]), -num(raw["Mid Y"]), num(raw["Rotation"])
        if (abs(raw_x - cad_x) > 0.00011 or abs(raw_y - cad_y) > 0.00011
                or abs((raw_rotation - cad_rotation + 180) % 360 - 180) > 0.001):
            raise ValueError(f"{name}/{ref}: baseline CPL no longer matches CAD origin/rotation")

        if entry:
            if entry["board"] != name:
                raise ValueError(f"{ref}: mapping assigned to wrong board")
            validate_mapping_identity(ref, entry, fp, item, cfg)
            fit = fit_check(entry, fp)
            tx, ty = entry["applied_translation_local_mm"]
            dx, dy = rotate_kicad(tx, ty, cad_rotation)
            x, y = cad_x + dx, cad_y + dy
            rotation = (cad_rotation + entry["supplier_to_CAD_local_rotation_deg"]) % 360
            decision = entry["placement_class"]
            status = entry.get("mapping_status", entry.get("evidence_note", "supplier-pad mapping candidate"))
        else:
            # No unknown IC, connector, diode, or mechanical part may silently
            # fall through as symmetric; only the known C/R classes qualify.
            require_known_nonpolar_passive(ref, fp, item, cfg)
            fit = None
            x, y, rotation = cad_x, cad_y, cad_rotation
            decision = "symmetric_nonpolar_passive"
            status = ("raw_CAD_origin_and_axis_preserved; two-pad electrical polarity is symmetric; "
                      "supplier model baseline is not separately mapped")

        candidate = dict(raw)
        candidate["Mid X"] = f"{fmt(x)}mm"
        candidate["Mid Y"] = f"{fmt(-y)}mm"
        candidate["Rotation"] = fmt(rotation)
        rows.append(candidate)
        per_ref.append({
            "ref": ref,
            "supplier_code": item[cfg["bom_code"]],
            "cad_footprint": item[cfg["bom_footprint"]],
            "raw_cpl": {"Mid X": raw["Mid X"], "Mid Y": raw["Mid Y"], "Rotation": raw["Rotation"]},
            "candidate_cpl": {"Mid X": candidate["Mid X"], "Mid Y": candidate["Mid Y"], "Rotation": candidate["Rotation"]},
            "candidate_origin_translation_local_mm": entry["applied_translation_local_mm"] if entry else [0.0, 0.0],
            "supplier_to_CAD_local_rotation_deg": entry["supplier_to_CAD_local_rotation_deg"] if entry else 0,
            "placement_class": decision,
            "mapping_status": status,
            "pin1_preview_status": entry.get("pin1_preview_status") if entry else "not_polar; axis copied from CAD",
            "numbered_pad_fit": fit,
        })

    target = OUT / name / "jlc-smt-cpl.csv"
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(raw_rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return {
        "raw_cpl": str(cfg["raw_cpl"].relative_to(ROOT)),
        "raw_cpl_sha256": sha256(cfg["raw_cpl"]),
        "candidate_cpl": str(target.relative_to(ROOT)),
        "candidate_cpl_sha256": sha256(target),
        "source_board": str(cfg["board"].relative_to(ROOT)),
        "source_board_sha256": sha256(cfg["board"]),
        "source_bom": str(cfg["raw_bom"].relative_to(ROOT)),
        "source_bom_sha256": sha256(cfg["raw_bom"]),
        "placements": per_ref,
        "pin1_checks": pin1_check_rows(name, per_ref, mapping_by_ref, fps),
    }


def main():
    data = json.loads(DATA.read_text())
    mapping_by_ref = data["reference_mappings"]
    OUT.mkdir(parents=True, exist_ok=True)
    boards = {name: build_board(name, cfg, mapping_by_ref) for name, cfg in BOARDS.items()}
    pending_pin1 = [f"{name}/{p['ref']}" for name, result in boards.items()
                    for p in result["placements"]
                    if p["pin1_preview_status"] == "pending_fresh_JLC_DFM_preview"]
    pending_body = [f"{name}/{p['ref']}" for name, result in boards.items()
                    for p in result["placements"]
                    if p["pin1_preview_status"] == "not_polar; body-axis review required"]
    unresolved = pending_pin1 + pending_body
    manifest = {
        "status": "BLOCKED_PENDING_JLC_DFM_PLACEMENT_PREVIEW",
        "ready_for_order": False,
        "source": "JLCEDA/EasyEDA Official Library",
        "source_links": ["https://lceda.cn/", "https://easyeda.com"],
        "mapping_evidence": str(DATA.relative_to(ROOT)),
        "method": "Apply supplier-library numbered-pad-to-CAD local rotation and translation. "
                  "Rotate the local origin translation by the CAD footprint angle, then convert "
                  "board Y to the JLC negative-Y convention. Candidate rotations are supplier-pad "
                  "mapping candidates; final JLC pin-1/model baseline must be checked in a fresh "
                  "order DFM preview.",
        "unresolved_pin1_previews": pending_pin1,
        "unresolved_body_alignment_previews": pending_body,
        "required_review": [
            "Upload these candidate CPL files in a fresh JLC order preview for both boards.",
            "For every polarized IC, diode/LED, connector and microphone, verify the rendered pin-1 mark against the numbered CAD pad and assembly reference.",
            "Check all component bodies against copper pads and the approved assembly reference, including U5, U32-U39, U1/U2/U4/U25/U26/U31/U40-U43, J1/J12/J13 and MK1.",
            "Save the JLC DFM result and preview screenshots for both boards; replace this gate only after those exact candidate files pass review.",
        ],
        "evidence": boards,
    }
    manifest_path = OUT / "candidate-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    pin1_rows = [row for result in boards.values() for row in result["pin1_checks"]]
    pin1_path = OUT / "pin1-checks.csv"
    fields = ["Board", "Designator", "LCSC Part #", "CAD footprint", "Expected CAD pin",
              "Candidate Rotation", "Expected CAD pin X mm", "Expected CAD pin Y mm",
              "Mapped supplier pin X mm", "Mapped supplier pin Y mm", "Pad-center residual mm",
              "Check status", "Release gate"]
    with pin1_path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(pin1_rows)
    readme = """# JLC placement candidate — BLOCKED\n\nThis separate candidate export does not replace the published raw CPL files or the historical outer handoff ZIP. Do not place an assembly order with it. For a new, unsubmitted JLC placement preview, use the existing controller/module Gerber ZIPs and unchanged SMT BOMs from the release directory, replacing only the CPL with the corresponding candidate CSV under `candidate/`.\n\nThe candidates apply numbered-pad mappings from the JLCEDA/EasyEDA Official Library to exact CAD footprint IDs, including local origin offsets. The candidate pin-1 coordinates are a numeric geometry check, not evidence that JLC uses the same placement/model baseline. A fresh JLC placement preview for both controller and module is still required. The old controller screenshot is diagnostic evidence only and does not approve these candidate files.\n\nBefore releasing, compare every polarity marker and package body to copper pads and the assembly-reference PDFs, including U5, U32–U39, U1/U2/U4/U25/U26/U31/U40–U43, J1/J12/J13, and MK1. Save the preview evidence and update the audit gate.\n\nSource for supplier pad and 3D-origin metadata: **JLCEDA/EasyEDA Official Library** ([JLCEDA](https://lceda.cn/), [EasyEDA](https://easyeda.com)). See `supplier-mappings.json` for package keys, normalized pad centers, transforms, residuals, API request details, and review state. See `candidate/pin1-checks.csv` for expected CAD pin coordinates and the corresponding predicted candidate coordinates.\n"""
    readme_path = ROOT / "review/jlc-placement/README-BLOCKED.md"
    readme_path.write_text(readme)

    # Candidate bundle includes candidate and historical reference files;
    # it never replaces or rewrites the published handoff ZIP.
    ZIP_PATH.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(readme_path, "README-BLOCKED.md")
        zf.write(DATA, "supplier-mappings.json")
        zf.write(manifest_path, "candidate-manifest.json")
        zf.write(pin1_path, "candidate/pin1-checks.csv")
        for name, cfg in BOARDS.items():
            zf.write(OUT / name / "jlc-smt-cpl.csv", f"candidate/{name}/jlc-smt-cpl.csv")
            zf.write(cfg["raw_cpl"], f"raw-reference/{name}/jlc-smt-cpl.csv")
            zf.write(cfg["raw_bom"], f"release/{name}/jlc-smt-bom.csv")
        for report in (ROOT / "review/jlc-placement").glob("parent-*.json"):
            zf.write(report, f"differential-evidence/{report.name}")
    print(json.dumps({"status": manifest["status"], "ready_for_order": False,
                      "controller_placements": len(boards["controller"]["placements"]),
                      "module_placements": len(boards["module"]["placements"]),
                      "mapped_references": len(mapping_by_ref),
                      "unresolved_pin1_previews": pending_pin1,
                      "unresolved_body_alignment_previews": pending_body,
                      "pin1_check_rows": len(pin1_rows),
                      "candidate_bundle": str(ZIP_PATH.relative_to(ROOT)),
                      "bundle_sha256": sha256(ZIP_PATH)}, indent=2))


if __name__ == "__main__":
    main()
