#!/usr/bin/env python3
"""Plan/apply A2 front silkscreen without changing electrical or pad geometry.

Dry-run is the default. Use --write to adopt the plan, then refill and run DRC.
Only this script's deterministic gr_text UUIDs are replaced on subsequent runs.
Existing reference/value text is hidden, never renamed, moved or resized.
The placement guard is conservative; final KiCad text/mask DRC remains required.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import uuid

from sexpr import A, child, children, dump, parse

ROOT = Path(__file__).resolve().parents[1]
NAMESPACE = uuid.UUID("7a414e1c-4c0a-48fc-8482-117ea6239cf5")
BOARD = (0.0, 0.0, 33.0, 40.0)
SEAL_CENTER = (15.0, 29.0)
# The actual gasket/cup is smaller; include float/print/ink-placement margin.
SEAL_RADII = (8.4, 11.4)
MASK_MARGIN = 0.20
BODY_MARGIN = 0.15
PROBE_NETS = {
    1: "VDD", 2: "GND", 3: "/BLE controller/SWDCLK",
    4: "/BLE controller/SWDIO", 5: "/BLE controller/RESET",
    6: "/BLE controller/SCK", 7: "/BLE controller/LRCK",
    8: "/Speaker output/SPK_P", 9: "/Speaker output/SPK_N",
    10: "/BLE controller/POWER_OK", 11: "+BATT",
    12: "/BLE controller/VBAT_ADC", 13: "/BLE controller/SDOUT",
    14: "/Speaker output/AMP_RUN", 15: "/BLE controller/AUDIO_EN",
}
LEGEND = [
    "1 VDD    2 GND", "3 SWCLK 4 SWDIO", "5 RESET 6 BCLK",
    "7 LRCK  8 SPK+", "9 SPK- 10 PGOOD", "11 BATT 12 ADC",
    "13 DATA 14 RUN", "15 ENABLE",
]
OWN_ROLES = ["title"] + [f"legend-{i}" for i in range(len(LEGEND))] + [
    f"probe-{i}" for i in PROBE_NETS
]
OWN_IDS = {str(uuid.uuid5(NAMESPACE, role)) for role in OWN_ROLES}


def owned(node):
    ident = child(node, "uuid") if isinstance(node, list) else None
    return bool(node and node[0] == "gr_text" and ident and ident[1] in OWN_IDS)


def overlap(a, b, margin=0.0):
    return not (a[2] + margin <= b[0] or b[2] + margin <= a[0]
                or a[3] + margin <= b[1] or b[3] + margin <= a[1])


def transform(fp, point):
    at = child(fp, "at")
    angle = math.radians(float(at[3]) if len(at) > 3 else 0.0)
    x, y = point
    # KiCad PCB coordinates use Y down. Footprint-local geometry has already
    # been mirrored by the source writer for backside instances.
    return (float(at[1]) + x * math.cos(angle) + y * math.sin(angle),
            float(at[2]) - x * math.sin(angle) + y * math.cos(angle))


def box(points, margin=0.0):
    return (min(p[0] for p in points) - margin,
            min(p[1] for p in points) - margin,
            max(p[0] for p in points) + margin,
            max(p[1] for p in points) + margin)


def rectangle(cx, cy, width, height, angle=0.0):
    angle = math.radians(angle)
    return [(cx + x * math.cos(angle) + y * math.sin(angle),
             cy - x * math.sin(angle) + y * math.cos(angle))
            for x in (-width / 2, width / 2) for y in (-height / 2, height / 2)]


def graphic_points(item):
    if item[0] == "fp_circle":
        center, end = child(item, "center"), child(item, "end")
        x, y = map(float, center[1:3])
        radius = math.dist((x, y), tuple(map(float, end[1:3])))
        return [(x + sx * radius, y + sy * radius)
                for sx in (-1, 1) for sy in (-1, 1)]
    if item[0] == "fp_poly":
        return [tuple(map(float, p[1:3])) for p in child(item, "pts")[1:]]
    points = []
    for key in ("start", "mid", "end"):
        p = child(item, key)
        if p:
            points.append(tuple(map(float, p[1:3])))
    if item[0] == "fp_rect" and len(points) == 2:
        (x1, y1), (x2, y2) = points
        return [(x1, y1), (x1, y2), (x2, y1), (x2, y2)]
    return points


def text_box(text, x, y, size, stroke):
    # Native KiCad9 GetEffectiveTextShape().BBox() for its default stroke font,
    # at 0.8 mm / 0.15 mm. GetBoundingBox() includes unused font-cell whitespace
    # and is substantially wider/taller than actual ink. Retain 25 um padding.
    # Final rendered-text DRC is still mandatory if the font/tool changes.
    digit_ink = {
        "1": (-.303571, -.512704, .303571, .437295),
        "2": (-.341666, -.512704, .303571, .437295),
        "3": (-.341666, -.512704, .303571, .437295),
        "4": (-.303571, -.550800, .341667, .437295),
        "5": (-.303571, -.512704, .303571, .437295),
        "6": (-.303571, -.512704, .303571, .437295),
        "7": (-.341666, -.512704, .341667, .437295),
        "8": (-.303571, -.512704, .303571, .437295),
        "9": (-.303571, -.512704, .303571, .437295),
        "10": (-.684524, -.512704, .684523, .437295),
        "11": (-.684524, -.512704, .684523, .437295),
        "12": (-.684524, -.512704, .684523, .437295),
        "13": (-.684524, -.512704, .684523, .437295),
        "14": (-.684524, -.550800, .722619, .437295),
        "15": (-.684524, -.512704, .684523, .437295),
    }
    if text in digit_ink and size == .8 and stroke == .15:
        left, top, right, bottom = digit_ink[text]
        return (x + left - .025, y + top - .025,
                x + right + .025, y + bottom + .025)
    if text == "14" and size == .7 and stroke == .15:
        # Only used if its full-size label cannot fit. Same native glyph-shape
        # measurement as above, with 20 um additional ink margin.
        return (x - .608333 - .020, y - .492300 - .020,
                x + .641666 + .020, y + .391033 + .020)
    # Conservative single-line KiCad stroke-font envelope, rather than guessing
    # that all characters have the narrow width of a digit. Final DRC measures
    # actual glyph strokes. This also reserves inter-label breathing room.
    width = size * max(1, len(text)) * 1.05 + stroke
    height = size + stroke
    return (x - width / 2, y - height / 2, x + width / 2, y + height / 2)


def radial_interval(bounds):
    x, y = SEAL_CENTER
    near = math.hypot(max(bounds[0] - x, 0, x - bounds[2]),
                      max(bounds[1] - y, 0, y - bounds[3]))
    far = max(math.hypot(px - x, py - y)
              for px in (bounds[0], bounds[2]) for py in (bounds[1], bounds[3]))
    return near, far


def physical_signature(doc):
    """Ignore exactly the two permitted changes: own silk and field hiding."""
    doc = copy.deepcopy(doc)
    doc[:] = [n for n in doc if not owned(n)]
    for fp in children(doc, "footprint"):
        for prop in children(fp, "property"):
            if prop[1] not in ("Reference", "Value"):
                continue
            prop[:] = [n for n in prop if not (
                isinstance(n, list) and n and n[0] == "hide")]
            effects = child(prop, "effects")
            if effects:
                effects[:] = [n for n in effects if not (
                    isinstance(n, list) and n and n[0] == "hide")]
    return dump(doc)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board", type=Path, default=ROOT / "hardware/cal-source-a2.kicad_pcb")
    parser.add_argument("--write", action="store_true", help="Adopt the planned silkscreen")
    parser.add_argument("--report", type=Path, help="Optional JSON plan/result file")
    args = parser.parse_args()
    original = args.board.read_text()
    before_hash = hashlib.sha256(original.encode()).hexdigest()
    doc = parse(original)
    signature = physical_signature(doc)
    footprints = children(doc, "footprint")
    refs = {str(next(p[2] for p in children(fp, "property")
                     if p[1] == "Reference")): fp for fp in footprints}
    assert len(footprints) == 53 and set(f"TP{i}" for i in PROBE_NETS) <= refs.keys(), \
        "Unexpected A2 board population; review script assumptions before use"
    doc[:] = [n for n in doc if not owned(n)]
    mask_boxes, body_boxes, silk_boxes = [], [], []
    for ref, fp in refs.items():
        for prop in children(fp, "property"):
            if prop[1] in ("Reference", "Value"):
                hide = child(prop, "hide")
                if hide:
                    hide[1:] = [A("yes")]
                else:
                    prop.append([A("hide"), A("yes")])
                effects = child(prop, "effects")
                if effects:
                    effects[:] = [n for n in effects if not (
                        isinstance(n, list) and n and n[0] == "hide")]
        for pad in children(fp, "pad"):
            layers = child(pad, "layers")
            if not any(layer in layers for layer in ("F.Mask", "*.Mask")):
                continue
            at, size = child(pad, "at"), child(pad, "size")
            # Serialized pad rotation is absolute, while its center is local
            # to the footprint. Do not apply the footprint angle twice.
            angle = float(at[3]) if len(at) > 3 else 0.0
            center = transform(fp, tuple(map(float, at[1:3])))
            mask_boxes.append(box(rectangle(*center, float(size[1]), float(size[2]), angle),
                                  MASK_MARGIN))
        if child(fp, "layer")[1] != "F.Cu":
            continue
        fab_points = []
        for graphic in fp:
            if not isinstance(graphic, list) or not graphic or not str(graphic[0]).startswith("fp_"):
                continue
            layer = child(graphic, "layer")
            if not layer:
                continue
            points = graphic_points(graphic)
            if not points:
                continue
            global_points = [transform(fp, p) for p in points]
            if layer[1] == "F.Fab":
                fab_points.extend(global_points)
            if layer[1] == "F.SilkS":
                stroke = child(graphic, "stroke")
                width = float(child(stroke, "width")[1]) if stroke else 0.15
                silk_boxes.append(box(global_points, width / 2 + 0.025))
        # LS1 is mounted several mm above the board: its F.Fab circle is an
        # acoustic reference, not an SMT body hiding the central legend.
        if fab_points and not ref.startswith("TP") and ref != "LS1":
            body_boxes.append(box(fab_points, BODY_MARGIN))
    # A tented front via has no exposed aperture and may carry silk. Respect
    # explicit per-via overrides; otherwise use the board's global setting.
    def front_tented(item, fallback=False):
        tenting = child(item, "tenting")
        if tenting is None:
            return fallback
        front = child(tenting, "front")
        if front is not None:
            return len(front) > 1 and front[1] == "yes"
        if A("front") in tenting[1:]:
            return True
        return fallback

    global_front_tented = front_tented(child(doc, "setup"))
    tented_vias_ignored = 0
    for via in children(doc, "via"):
        if front_tented(via, global_front_tented):
            tented_vias_ignored += 1
            continue
        at, size = child(via, "at"), child(via, "size")
        r = float(size[1]) / 2 + MASK_MARGIN
        x, y = map(float, at[1:3])
        mask_boxes.append((x - r, y - r, x + r, y + r))

    planned, occupied = [], []

    def legal(bounds):
        if not (BOARD[0] + 0.30 <= bounds[0] and BOARD[1] + 0.30 <= bounds[1]
                and bounds[2] <= BOARD[2] - 0.30 and bounds[3] <= BOARD[3] - 0.30):
            return False
        near, far = radial_interval(bounds)
        if near < SEAL_RADII[1] and far > SEAL_RADII[0]:
            return False
        return not any(overlap(bounds, other) for other in
                       mask_boxes + body_boxes + silk_boxes + occupied)

    def add(role, text, x, y, size, stroke):
        bounds = text_box(text, x, y, size, stroke)
        if not legal(bounds):
            return False
        doc.append([A("gr_text"), text,
                    [A("at"), A(str(round(x, 4))), A(str(round(y, 4))), A("0")],
                    [A("layer"), "F.SilkS"],
                    [A("uuid"), str(uuid.uuid5(NAMESPACE, role))],
                    [A("effects"), [A("font"), [A("size"), A(str(size)), A(str(size))],
                                    [A("thickness"), A(str(stroke))]]]])
        occupied.append(bounds)
        planned.append(dict(role=role, text=text, at=[round(x, 4), round(y, 4)],
                            size_mm=size, stroke_mm=stroke, conservative_box=list(bounds)))
        return True

    assert add("title", "CAL A2", 15.0, 22.4, 1.0, 0.15), "Central title area obstructed"
    for i, text in enumerate(LEGEND):
        assert add(f"legend-{i}", text, 15.0, 24.2 + 1.45 * i, 0.80, 0.12), \
            f"Central legend line{i} obstructed; inspect baffle/copper changes"
    preferred = {
        1: [(-1.4, 0)], 2: [(-1.4, 0)], 3: [(1.5, -0.3)],
        4: [(1.5, -0.2), (1.5, 0)], 5: [(1.5, 0)], 6: [(-1.2, 0.9)],
        7: [(1.25, 0.9), (1.1, 0.9)], 8: [(1.5, 0)], 9: [(1.5, 0)],
        10: [(-1.7, 0)], 11: [(-1.6, 0)], 12: [(0, -1.5)],
        13: [(-1.5, 0)], 14: [(0, 1.5)], 15: [(0, 1.5)],
    }
    for i, net in PROBE_NETS.items():
        fp = refs[f"TP{i}"]
        pad = children(fp, "pad")
        assert len(pad) == 1 and child(pad[0], "net")[-1] == net, \
            f"TP{i} no longer matches its functional legend"
        x, y = transform(fp, tuple(map(float, child(pad[0], "at")[1:3])))
        candidates = list(preferred.get(i, []))
        for radius in (1.4, 1.7, 2.0, 2.3, 2.6):
            for degrees in (0, 180, 90, 270, 45, 135, 225, 315, 30, 150, 210, 330, 60, 120, 240, 300):
                angle = math.radians(degrees)
                candidates.append((radius * math.cos(angle), radius * math.sin(angle)))
        dense = [(dx / 10, dy / 10)
                 for dx in range(-28, 29) for dy in range(-28, 29)
                 if 1.0 <= math.hypot(dx / 10, dy / 10) <= 2.8]
        dense.sort(key=lambda p: (math.hypot(*p), min(abs(p[0]), abs(p[1])), p))
        candidates.extend(dense)
        fitted = False
        # Label14 is trapped between two 1 mm test pads and three passive
        # bodies. Preserve 0.15 mm stroke; allow 0.7 mm height if 0.8 cannot fit.
        for label_size in ([.8, .7] if i == 14 else [.8]):
            for dx, dy in candidates:
                if add(f"probe-{i}", str(i), x + dx, y + dy, label_size, 0.15):
                    fitted = True
                    break
            if fitted:
                break
        if not fitted:
            vicinity = (x - 3, y - 3, x + 3, y + 3)
            detail = {"probe": i, "mask_boxes": [q for q in mask_boxes if overlap(q, vicinity)],
                      "body_boxes": [q for q in body_boxes if overlap(q, vicinity)],
                      "silk_boxes": [q for q in silk_boxes if overlap(q, vicinity)],
                      "already_planned": planned}
            raise RuntimeError(f"No safe label location near TP{i}; no PCB changes written. "
                               + json.dumps(detail))
    assert physical_signature(doc) == signature, "Unexpected change outside permitted silkscreen/visibility"
    result = dump(doc) + "\n"
    report = dict(board=str(args.board), written=args.write, before_sha256=before_hash,
                  proposed_sha256=hashlib.sha256(result.encode()).hexdigest(),
                  footprint_reference_value_fields_hidden=True,
                  field_strings_and_copper_unchanged=True, labels=planned,
                  front_tented_vias_ignored=tented_vias_ignored,
                  seal_no_ink_radii_mm=SEAL_RADII,
                  notes=["Conservative planning guard; native rendered-text/mask DRC still required.",
                         "Central legend lies inside the acoustic seal; no silk is added on its annulus.",
                         "Only script-owned deterministic gr_text UUIDs are replaced."])
    if args.write:
        if args.board.read_text() != original:
            raise RuntimeError("PCB changed concurrently; no silkscreen changes written")
        args.board.write_text(result)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
