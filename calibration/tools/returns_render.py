"""Replay the drawing commands recorded by tools/returns_render.mjs to PNG.

    python3 calibration/tools/returns_render.py <frames-THEME.json> <outdir>

Each frame (one view/option combination) becomes <outdir>/<theme>-<name>.png.
Approximate (PIL has no anti-aliased paths or clip paths: clips become masks,
dashes are drawn segment by segment), but faithful in geometry and colour.
"""
import base64
import json
import math
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT_PATHS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf"]
BOLD_PATHS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"]


def font(size, bold):
    for p in BOLD_PATHS if bold else FONT_PATHS:
        if Path(p).exists():
            return ImageFont.truetype(p, max(6, int(round(size))))
    return ImageFont.load_default()


def color(c, alpha):
    c = c.strip()
    a = 1.0
    if c.startswith("#"):
        h = c[1:]
        if len(h) == 3:
            h = "".join(x * 2 for x in h)
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    else:
        m = re.match(r"rgba?\(([^)]*)\)", c)
        parts = [float(x) for x in m.group(1).split(",")] if m else [255, 0, 255]
        r, g, b = parts[:3]
        if len(parts) > 3:
            a = parts[3]
    return (int(r), int(g), int(b), int(round(255 * max(0.0, min(1.0, a * alpha)))))


def mask_of(size, paths):
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    for p in paths:
        if len(p) >= 3:
            d.polygon([tuple(q) for q in p], fill=255)
    return m


def dashed(points, dash):
    if not dash or sum(dash) <= 0:
        return [points]
    out, cur, on, i, left = [], [points[0]], True, 0, dash[0]
    for a, b in zip(points, points[1:]):
        seg = math.dist(a, b)
        pos = 0.0
        while seg - pos > left:
            pos += left
            t = pos / seg if seg else 0
            p = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            if on:
                cur.append(p)
                out.append(cur)
            cur = [p]
            on = not on
            i = (i + 1) % len(dash)
            left = dash[i]
        left -= seg - pos
        if on:
            cur.append(b)
        else:
            cur = [b]
    if on and len(cur) > 1:
        out.append(cur)
    return out


def render(frame):
    w, h = frame["width"], frame["height"]
    img = Image.new("RGBA", (w, h), color(frame["bg"], 1.0))
    for op in frame["ops"]:
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        kind = op["op"]
        if kind == "clear":
            continue
        if kind == "fill":
            c = color(op["color"], op["alpha"])
            for p in op["paths"]:
                if len(p) >= 3:
                    d.polygon([tuple(q) for q in p], fill=c)
        elif kind == "stroke":
            c = color(op["color"], op["alpha"])
            width = max(1, int(round(op["width"])))
            for p in op["paths"]:
                pts = [tuple(q) for q in p]
                if p and isinstance(p, list) and len(pts) >= 2:
                    for part in dashed(pts, op.get("dash") or []):
                        d.line(part, fill=c, width=width, joint="curve")
        elif kind == "text":
            f = font(op["size"], op["bold"])
            c = color(op["color"], op["alpha"])
            l, t, r, b = d.textbbox((0, 0), op["text"], font=f)
            tw, th = r - l, b - t
            ax = {"center": -tw / 2, "right": -tw, "end": -tw}.get(op["align"], 0)
            ay = {"top": 0, "middle": -th / 2, "bottom": -th}.get(op["baseline"], -th)
            if abs(op["rot"]) > 1e-3:
                tmp = Image.new("RGBA", (tw + 4, th + 4), (0, 0, 0, 0))
                ImageDraw.Draw(tmp).text((2 - l, 2 - t), op["text"], font=f, fill=c)
                tmp = tmp.rotate(-math.degrees(op["rot"]), expand=True)
                layer.alpha_composite(tmp, (int(op["at"][0] - tmp.width / 2), int(op["at"][1] - tmp.height / 2)))
            else:
                d.text((op["at"][0] + ax - l, op["at"][1] + ay - t), op["text"], font=f, fill=c)
        elif kind == "image":
            src = Image.frombytes("RGBA", (op["w"], op["h"]), base64.b64decode(op["rgba"]))
            sx, sy, sw, sh = op["src"]
            src = src.crop((int(sx), int(sy), int(sx + sw), int(sy + sh)))
            (x0, y0), (x1, y1) = op["dst"]
            dw, dh = max(1, int(round(x1 - x0))), max(1, int(round(y1 - y0)))
            src = src.resize((dw, dh), Image.BILINEAR if op["smooth"] else Image.NEAREST)
            if op["alpha"] < 1:
                a = src.getchannel("A").point(lambda v: int(v * op["alpha"]))
                src.putalpha(a)
            ox, oy = int(round(x0)), int(round(y0))
            if ox < 0 or oy < 0:
                src = src.crop((max(0, -ox), max(0, -oy), src.width, src.height))
                ox, oy = max(0, ox), max(0, oy)
            layer.alpha_composite(src, (ox, oy))
        if op.get("clip"):
            m = mask_of((w, h), op["clip"])
            a = Image.composite(layer.getchannel("A"), Image.new("L", (w, h), 0), m)
            layer.putalpha(a)
        img.alpha_composite(layer)
    return img


def main():
    frames = json.loads(Path(sys.argv[1]).read_text())
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for f in frames["frames"]:
        p = out / f"{frames['theme']}-{f['name']}.png"
        render(f).convert("RGB").save(p)
        print(p)


if __name__ == "__main__":
    main()
