#!/usr/bin/env python3
"""Render an actual Gerber layer for visual review, with optional millimetre bounds."""
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent/'pythonlib'))
from gerbonara import GerberFile
import cairosvg

source, target = map(Path, sys.argv[1:3])
bounds = json.loads(sys.argv[3]) if len(sys.argv)>3 else None
svg = str(GerberFile.open(source).to_svg(force_bounds=bounds, margin=.2))
target.with_suffix('.svg').write_text(svg)
cairosvg.svg2png(bytestring=svg.encode(), write_to=str(target), output_width=1200,
                background_color='white')
print(target)
