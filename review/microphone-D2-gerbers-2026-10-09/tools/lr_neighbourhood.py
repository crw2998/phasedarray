"""Everything within 0.6 mm of the rerouted Net-(J1-LR) copper near MK1, object by object.

    lr_neighbourhood.py RELEASE_DIR

Lists, for the F.Cu Gerber: spacing from the LR tracks and from the LR pad to the MK1 ground ring,
to every other copper object nearby, to solder-mask openings of other nets, to paste apertures and
to drilled holes.
"""
import sys, os, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d2common as C
from shapely.ops import unary_union, nearest_points
from shapely.geometry import box, Point
cg = C.cg

rel = sys.argv[1]
cu = C.layer(rel, "F_Cu")
mask = C.layer(rel, "F_Mask")
paste = C.layer(rel, "F_Paste")
win = box(11.5, 34 - 26.0, 18.0, 34 - 20.0)            # region around MK1 (top view x 11.5..18, y 20..26)
ax = Point(C.AXIS_U)

lr = [o for o in cu if C.net_of(o) == "Net-(J1-LR)"]
lr_tracks = unary_union([o.geom for o in lr if o.kind == "draw"])
lr_tracks_near = lr_tracks.intersection(win)
lr_pad = next(o for o in lr if C.pad_of(o) == "MK1.4").geom
ring = next(o for o in cu if C.pad_of(o) == "MK1.5")
print("MK1 ground ring (pad 5) as plotted: inner radius %.4f, outer radius %.4f about the acoustic axis" % (
    ring.geom.distance(ax), max(math.hypot(x - ax.x, y - ax.y) for x, y in ring.geom.exterior.coords)))


def gap(a, b):
    d = a.distance(b)
    p, q = nearest_points(a, b)
    return d, C.top((p.x + q.x) / 2, (p.y + q.y) / 2)


d, at = gap(lr_tracks, ring.geom)
print(f"LR tracks to ring copper:            {d:.4f} mm at {at}   (overlap area {lr_tracks.intersection(ring.geom).area:.6f} mm2)")
d, at = gap(lr_pad, ring.geom)
print(f"LR pad MK1.4 to ring copper:         {d:.4f} mm at {at}")
print("\nOther-net copper within 0.6 mm of the LR copper inside the MK1 window (top view x 11.5..18, y 20..26):")
rows = []
for o in cu:
    if C.net_of(o) == "Net-(J1-LR)" or not o.geom.intersects(win.buffer(1.0)):
        continue
    for nm, g in (("LR tracks", lr_tracks_near), ("LR pad MK1.4", lr_pad)):
        d, at = gap(g, o.geom)
        if d < 0.6:
            what = f"{o.kind} {C.pad_of(o) or ''} [{C.net_of(o)}] {o.ap}"
            if o.kind == "draw":
                (x1, y1), (x2, y2) = o.extra["pts"]
                what += f" {C.top(x1, y1)}->{C.top(x2, y2)}"
            rows.append((d, nm, what, at))
for d, nm, what, at in sorted(rows):
    print(f"   {d:.4f}  {nm:<13} to {what}  at {at}")

print("\nSolder-mask openings (F.Mask) within 0.6 mm of the LR tracks in the MK1 window:")
mrows = []
for o in mask:
    if not o.dark:
        raise SystemExit("clear polarity in mask layer not expected")
    if o.geom.intersects(win.buffer(1.0)):
        d, at = gap(lr_tracks_near, o.geom)
        if d < 0.6:
            mrows.append((d, f"{o.kind} {C.pad_of(o) or ''} {o.ap}", at, lr_tracks_near.intersection(o.geom).area))
for d, what, at, ov in sorted(mrows):
    print(f"   {d:.4f}  LR track to opening {what} at {at}" + (f"   TRACK EXPOSED {ov:.5f} mm2" if ov > 0 else ""))
mask_img = unary_union([o.geom for o in mask])
exposed = lr_tracks.intersection(mask_img)
print(f"LR track copper lying inside any mask opening: {exposed.area:.6f} mm2")
pad4_open = [o for o in mask if o.kind == 'flash' and o.geom.intersects(lr_pad)]
for o in pad4_open:
    b = o.geom.bounds
    print(f"MK1.4 mask opening: {b[2]-b[0]:.4f} x {b[3]-b[1]:.4f} mm at {C.top(*o.pos)}; LR track inside it: {lr_tracks.intersection(o.geom).area:.5f} mm2 (the track ends at the pad centre)")

print("\nPaste apertures (F.Paste) vs LR track:")
paste_img = unary_union([o.geom for o in paste if o.geom is not None])
d, at = gap(lr_tracks_near, paste_img.difference(lr_pad.buffer(0.2)))
print(f"   LR track to nearest paste aperture that is not on its own pad: {d:.4f} mm at {at}")

print("\nDrilled holes vs LR copper (whole net):")
allr = unary_union([o.geom for o in lr])
for which in ("PTH", "NPTH"):
    for h in C.drills(rel, which):
        d = allr.distance(h.geom)
        if d < 1.5:
            print(f"   {which} {h.kind} {h.ap} at {C.top(*h.pos)}: {d:.4f} mm" + ("  (inside LR copper: its own pin)" if d == 0 else ""))
