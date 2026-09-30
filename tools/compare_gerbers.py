#!/usr/bin/env python3
"""Compare exported Gerber primitives independently of comments/drawing order.

Preserves primitive polarity. Polygon vertices are normalized, and circles/arcs
are sampled to 0.1 micrometre chord error then rounded to a 1 nm coordinate grid.
A match proves equality of the primitive multiset, not arbitrary dark/clear
overpainting order. Ordered polarity changes must still be reviewed if present.
"""
import collections
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent/'pythonlib'))
from gerbonara import GerberFile, ExcellonFile
from gerbonara.utils import MM
from gerbonara.graphic_primitives import ArcPoly
from shapely.geometry import Polygon
from shapely import set_precision

def primitives(path):
    items=[]
    loader=ExcellonFile if Path(path).suffix=='.drl'else GerberFile
    for obj in loader.open(path).objects:
        for p in obj.to_primitives(unit=MM):
            poly=p if isinstance(p,ArcPoly)else p.to_arc_poly()
            xy=poly.approximate_arcs(max_error=.0001).outline
            if len(xy)<3:continue
            shape=Polygon(xy)
            if not shape.is_valid:shape=shape.buffer(0)
            shape=set_precision(shape,.000001).normalize()
            items.append((p.polarity_dark,shape.wkb_hex))
    return collections.Counter(items)

def compare(a,b):
    x,y=primitives(a),primitives(b)
    return {'provided':str(a),'independent':str(b),'primitives_provided':x.total(),
        'primitives_independent':y.total(),'primitive_multiset_equal':x==y,
        'unmatched_provided':(x-y).total(),'unmatched_independent':(y-x).total()}

if __name__=='__main__':print(json.dumps(compare(*map(Path,sys.argv[1:3])),indent=2))
