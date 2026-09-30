# E4 controller route and DRC review

The final controller board is `cad/kicad9-pcb/controller-E4/mic-controller.kicad_pcb`; the E4 native-board path was synchronized to this routed board. The source netlist check reports 87 nets and 477 electrical pads with zero mismatches. Official KiCad 9.0.2 strict DRC (`--severity-all`) reports zero violations and zero unconnected items; the machine-readable report is included as `controller/official-drc.json` in the JLC handoff.

The DCK replacement shifts the buffer pad rows outward and all affected nets are rerouted. Independent route/placement review found no added signal vias, no new close via pairs and no long non-45° segments. Reported route-length deltas versus E3: PDM_CLK +0.125 mm, +1V8 +0.997 mm, OE_N +2.979 mm, and each output +0.302 mm. U32–U39 local decouplers remain approximately 1.90–2.07 mm from VCC pads. The moved U32 via clears the output-pad escape. Fill zones before reproducing DRC; the release board was refilled before final checks.

The CPL stays unchanged because component centers, rotations and side assignments are unchanged. Verify the live JLC placement preview and the antenna/SD/mechanical clearances against the included PDFs and fabrication notes.
