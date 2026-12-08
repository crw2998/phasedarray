"""Figures for the D2 Gerber review.

    figures_d2.py D1_DIR D2_DIR OUT_DIR
"""
import sys, os, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d2common as C
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import PathPatch, Circle
from matplotlib.path import Path
from shapely.ops import unary_union
from shapely.geometry import box
cg = C.cg

d1, d2, out = sys.argv[1:4]
os.makedirs(out, exist_ok=True)

NETCOL = {"GND": "#9aa3ad", "Net-(J1-LR)": "#d1495b", "/MIC_CLK": "#2e86ab", "/MIC_DATA": "#3c9d5d",
          "+1V8_MIC": "#e09f3e", "Net-(J1-DATA)": "#7b5ea7", "Net-(J1-SHELL)": "#8c6d46"}
INK, MUTED = "#1f2933", "#52606d"


def patch(ax, g, **kw):
    """Draw a shapely (multi)polygon with holes; top-view coordinates (Y flipped)."""
    for p in C.polys(g):
        verts, codes = [], []
        for ring in [p.exterior] + list(p.interiors):
            pts = [(x, 34 - y) for x, y in ring.coords]
            verts += pts
            codes += [Path.MOVETO] + [Path.LINETO] * (len(pts) - 2) + [Path.CLOSEPOLY]
        ax.add_patch(PathPatch(Path(verts, codes), **kw))


def by_net(objs):
    g = {}
    for o in objs:
        g.setdefault(C.net_of(o) or "(none)", []).append(o.geom)
    return {n: unary_union(v) for n, v in g.items()}


def draw_copper(ax, objs, win):
    nets = by_net(objs)
    for n in sorted(nets, key=lambda n: n != "GND"):
        patch(ax, nets[n].intersection(win), facecolor=NETCOL.get(n, "#c9ced4"), edgecolor="none", alpha=0.95, zorder=2 if n == "GND" else 3)


def frame(ax, x0, x1, y0, y1, title):
    ax.set_xlim(x0, x1); ax.set_ylim(y1, y0); ax.set_aspect("equal")
    ax.set_title(title, fontsize=10, color=INK, loc="left")
    ax.tick_params(labelsize=7, colors=MUTED)
    for s in ax.spines.values():
        s.set_color("#cbd2d9")
    ax.set_xlabel("X, mm (top view)", fontsize=7, color=MUTED); ax.set_ylabel("Y, mm", fontsize=7, color=MUTED)


L = {t: {k: C.layer(d, k) for k in ("F_Cu", "F_Mask", "F_Paste", "B_Cu")} for t, d in (("D1", d1), ("D2", d2))}
npth = C.drills(d2, "NPTH"); pth = C.drills(d2, "PTH")

# ---- figure 1: MK1 area, D1 vs D2 -----------------------------------------------------------------
x0, x1, y0, y1 = 11.6, 17.4, 20.6, 25.4
win = box(x0, 34 - y1, x1, 34 - y0)
fig, axs = plt.subplots(1, 2, figsize=(12.5, 5.6), dpi=170)
for ax, tag in zip(axs, ("D1", "D2")):
    frame(ax, x0, x1, y0, y1, f"{tag} top copper at MK1" + (" (as ordered)" if tag == "D1" else " (replacement)"))
    ax.set_facecolor("#f7f9fb")
    draw_copper(ax, L[tag]["F_Cu"], win)
    m = unary_union([o.geom for o in L[tag]["F_Mask"]]).intersection(win)
    patch(ax, m, facecolor="none", edgecolor="#0b6e4f", linewidth=0.9, linestyle="--", zorder=5)
    for h in npth + pth:
        if h.geom.intersects(win):
            patch(ax, h.geom, facecolor="white", edgecolor=INK, linewidth=0.6, zorder=6)
    lr = unary_union([o.geom for o in L[tag]["F_Cu"] if C.net_of(o) == "Net-(J1-LR)"])
    ring = next(o.geom for o in L[tag]["F_Cu"] if C.pad_of(o) == "MK1.5")
    ov = lr.intersection(ring)
    if ov.area > 0:
        for p in C.polys(ov):
            c = p.centroid
            ax.add_patch(Circle((c.x, 34 - c.y), 0.16, facecolor="none", edgecolor="#b00020", linewidth=1.4, zorder=8))
        ax.text(16.25, 24.75, "LR track overlaps the\nground ring at 3 places", fontsize=8, color="#b00020", ha="left", va="center")
    else:
        from shapely.ops import nearest_points
        trk = unary_union([o.geom for o in L[tag]["F_Cu"] if C.net_of(o) == "Net-(J1-LR)" and o.kind == "draw"])
        a, b = nearest_points(trk, ring)
        ax.annotate("", xy=(15.72, 23.0), xytext=(16.02, 23.0), arrowprops=dict(arrowstyle="<->", color=INK, lw=0.8), zorder=9)
        ax.text(16.3, 23.0, f"{trk.distance(ring):.3f} mm\ntrack to ring", fontsize=8, color=INK, ha="left", va="center")
        pad4 = next(o.geom for o in L[tag]["F_Cu"] if C.pad_of(o) == "MK1.4")
        a, b = nearest_points(pad4, ring)
        ax.annotate(f"{pad4.distance(ring):.3f} mm pad 4 to ring\n(unchanged from D1)", xy=((a.x + b.x) / 2, 34 - (a.y + b.y) / 2), xytext=(11.75, 25.15),
                    fontsize=8, color=INK, arrowprops=dict(arrowstyle="-", color=INK, lw=0.6), zorder=9)
    for o in L[tag]["F_Cu"]:
        p = o.attrs.get(".P")
        if p and p[0] == "MK1" and p[1] != "5":
            ax.text(o.pos[0], 34 - o.pos[1], p[1], fontsize=8, color="white", ha="center", va="center", zorder=10, fontweight="bold")
    ax.text(14.68, 22.05, "5 (GND ring)", fontsize=7, color=INK, ha="center", va="center", zorder=10)
handles = [plt.Rectangle((0, 0), 1, 1, color=NETCOL[n]) for n in ("GND", "Net-(J1-LR)", "/MIC_CLK", "/MIC_DATA", "+1V8_MIC")]
handles.append(plt.Line2D([0], [0], color="#0b6e4f", linestyle="--", linewidth=0.9))
fig.legend(handles, ["GND", "Net-(J1-LR)", "/MIC_CLK", "/MIC_DATA", "+1V8_MIC", "solder-mask opening"], loc="lower center", ncol=6, fontsize=8, frameon=False)
fig.tight_layout(rect=(0, 0.05, 1, 1))
fig.savefig(os.path.join(out, "01-mk1-top-copper-D1-vs-D2.png")); plt.close(fig)

# ---- figure 2: whole-board difference map ---------------------------------------------------------
g1, g2 = cg.paint(L["D1"]["F_Cu"]), cg.paint(L["D2"]["F_Cu"])
fig, ax = plt.subplots(figsize=(7.2, 7.6), dpi=170)
frame(ax, -0.5, 30.5, -0.5, 34.5, "Top copper, D2 against D1: what was removed and what was added")
ax.set_facecolor("white")
patch(ax, g1.intersection(g2), facecolor="#dde2e7", edgecolor="none", zorder=1)
patch(ax, g1.difference(g2).buffer(0.03), facecolor="#d1495b", edgecolor="none", zorder=3)
patch(ax, g2.difference(g1).buffer(0.03), facecolor="#2e86ab", edgecolor="none", zorder=4)
ax.plot([0, 30, 30, 0, 0], [0, 0, 34, 34, 0], color=INK, lw=0.7)
ax.add_patch(plt.Rectangle((11.6, 20.6), 5.8, 4.8, fill=False, edgecolor=INK, lw=0.7, linestyle=":"))
ax.text(17.6, 21.0, "LR reroute at MK1", fontsize=8, color=INK, va="center")
ax.add_patch(plt.Rectangle((4.6, 23.6), 1.9, 1.8, fill=False, edgecolor=INK, lw=0.7, linestyle=":"))
ax.text(6.7, 25.2, "ground fill now reaches\nbelow TP4", fontsize=8, color=INK, va="center")
fig.legend([plt.Rectangle((0, 0), 1, 1, color=c) for c in ("#dde2e7", "#d1495b", "#2e86ab")],
           ["copper in both", "only in D1 (removed)", "only in D2 (added)"], loc="lower center", ncol=3, fontsize=8, frameon=False)
fig.tight_layout(rect=(0, 0.04, 1, 1))
fig.savefig(os.path.join(out, "02-top-copper-difference-map.png")); plt.close(fig)

# ---- figure 3: TP4 / H1 patch ---------------------------------------------------------------------
x0, x1, y0, y1 = 2.6, 7.4, 22.8, 26.4
win = box(x0, 34 - y1, x1, 34 - y0)
fig, axs = plt.subplots(1, 2, figsize=(11, 4.6), dpi=170)
for ax, tag in zip(axs, ("D1", "D2")):
    frame(ax, x0, x1, y0, y1, f"{tag} top copper at TP4 and locator hole H1")
    ax.set_facecolor("#f7f9fb")
    draw_copper(ax, L[tag]["F_Cu"], win)
    m = unary_union([o.geom for o in L[tag]["F_Mask"]]).intersection(win)
    patch(ax, m, facecolor="none", edgecolor="#0b6e4f", linewidth=0.9, linestyle="--", zorder=5)
    for h in npth + pth:
        if h.geom.intersects(win):
            patch(ax, h.geom, facecolor="white", edgecolor=INK, linewidth=0.6, zorder=6)
    ax.text(4.0, 25.0, "H1\nØ2.00 NPTH", fontsize=7, color=INK, ha="center", va="center", zorder=7)
    ax.text(6.0, 24.0, "TP4", fontsize=7, color=INK, ha="center", va="center", zorder=7)
fig.tight_layout()
fig.savefig(os.path.join(out, "03-tp4-ground-fill-D1-vs-D2.png")); plt.close(fig)

# ---- figure 4: pointed pour corners left by the refill ---------------------------------------------
x0, x1, y0, y1 = 7.2, 11.9, 21.2, 24.9
win = box(x0, 34 - y1, x1, 34 - y0)
fig, axs = plt.subplots(1, 2, figsize=(12.5, 5.4), dpi=170)
for ax, tag in zip(axs, ("D1", "D2")):
    frame(ax, x0, x1, y0, y1, f"{tag}: ground-pour copper narrower than 0.15 mm (red, drawn enlarged)")
    ax.set_facecolor("#f7f9fb")
    draw_copper(ax, L[tag]["F_Cu"], win)
    g = cg.paint(L[tag]["F_Cu"])
    w = 0.15
    opened = g.buffer(-w / 2 + 1e-6, join_style="mitre").buffer(w / 2 - 1e-6, join_style="mitre")
    patch(ax, g.difference(opened.buffer(1e-4)).intersection(win).buffer(0.012), facecolor="#b00020", edgecolor="none", zorder=6)
    for h in npth + pth:
        if h.geom.intersects(win):
            patch(ax, h.geom, facecolor="white", edgecolor=INK, linewidth=0.6, zorder=7)
    for o in L[tag]["F_Cu"]:
        p = o.attrs.get(".P")
        if p and o.kind == "flash" and o.geom.intersects(win):
            ax.text(o.pos[0], 34 - o.pos[1], f"{p[0]}.{p[1]}", fontsize=6, color=INK, ha="center", va="center", zorder=8)
fig.tight_layout()
fig.savefig(os.path.join(out, "04-pour-corner-slivers-D1-vs-D2.png")); plt.close(fig)
print("figures written to", out)
