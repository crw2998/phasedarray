"""Refill every zone of a SCRATCH copy of the board with KiCad's own filler and save it in place.

    python3 refill_scratch.py SCRATCH_PCB        (system python with the pcbnew module, not the venv)
"""
import os, sys
import pcbnew
p = os.path.realpath(sys.argv[1])
REPO = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
assert not p.startswith(REPO + os.sep), "refuses to refill a board inside the repository; give it a scratch copy"
b = pcbnew.LoadBoard(p)
b.BuildConnectivity()
ok = pcbnew.ZONE_FILLER(b).Fill(b.Zones())
print("pcbnew", pcbnew.Version(), "zones:", len(b.Zones()), "fill ok:", bool(ok))
for z in b.Zones():
    print("   zone", z.GetNetname(), "layers", [b.GetLayerName(l) for l in z.GetLayerSet().Seq()], "clearance", pcbnew.ToMM(z.GetLocalClearance() or 0),
          "min width", pcbnew.ToMM(z.GetMinThickness()), "pad connection", z.GetPadConnection(), "thermal gap", pcbnew.ToMM(z.GetThermalReliefGap()),
          "spoke", pcbnew.ToMM(z.GetThermalReliefSpokeWidth()), "island mode", z.GetIslandRemovalMode(), "priority", z.GetAssignedPriority())
pcbnew.SaveBoard(p, b)
