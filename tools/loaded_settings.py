#!/usr/bin/env python3
"""Inspect the actual settings loaded by official KiCad, not just JSON keys."""
import json
import sys
import pcbnew

b=pcbnew.LoadBoard(sys.argv[1]);s=b.GetDesignSettings()
required={'m_MinClearance':.127,'m_HoleClearance':.20,'m_CopperEdgeClearance':.20,
    'm_SilkClearance':.15,'m_MinSilkTextHeight':1.,'m_MinSilkTextThickness':.15,
    'm_HoleToHoleMin':.20,'m_SolderMaskMinWidth':.10,'m_SolderMaskToCopperClearance':.09}
loaded={key:getattr(s,key)/1e6 for key in required}
issues=[{'setting':k,'loaded_mm':loaded[k],'required_min_mm':v}for k,v in required.items()if loaded[k]+1e-9<v]
print(json.dumps({'board':sys.argv[1],'loaded_mm':loaded,'settings_below_minimum':issues,
    'allow_mask_bridges_in_footprints':s.m_AllowSoldermaskBridgesInFPs,
    'note':'Custom component-hole/annulus rules are checked by the accompanying .kicad_dru and official DRC.'},indent=2))
