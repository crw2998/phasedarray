"""Shared revision and explicit layout selection for every pipeline stage."""
import os,json
from pathlib import Path
SOURCE=Path(__file__).resolve().parent
LAYOUT=os.environ.get("ARRAY_LAYOUT","long-05")
if LAYOUT != "long-05":raise ValueError("v9 currently implements long-05 only")
ROOT=SOURCE/"variants"/LAYOUT
OUT=ROOT/"output"
P=json.loads((ROOT/"parameters.json").read_text())
G=json.loads((ROOT/P["geometry_file"]).read_text())
