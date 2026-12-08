# Historical JLC placement candidate — BLOCKED

A subsequent [live preorder review](live-preview/REVIEW.md) checked these exact candidate CPLs. Use the new [placement-reviewed bundle](../../jlcpcb/E4-D1-placement-reviewed.zip) for current uploads. This document and the original blocked candidate ZIP retain the earlier gate state; final supplier DFM/process approval is still pending.

This separate candidate export does not replace the published raw CPL files or the historical outer handoff ZIP. Do not place an assembly order with it. For a new, unsubmitted JLC placement preview, use the existing controller/module Gerber ZIPs and unchanged SMT BOMs from the release directory, replacing only the CPL with the corresponding candidate CSV under `candidate/`.

The candidates apply numbered-pad mappings from the JLCEDA/EasyEDA Official Library to exact CAD footprint IDs, including local origin offsets. The candidate pin-1 coordinates are a numeric geometry check, not evidence that JLC uses the same placement/model baseline. A fresh JLC placement preview for both controller and module is still required. The old controller screenshot is diagnostic evidence only and does not approve these candidate files.

Before releasing, compare every polarity marker and package body to copper pads and the assembly-reference PDFs, including U5, U32–U39, U1/U2/U4/U25/U26/U31/U40–U43, J1/J12/J13, and MK1. Save the preview evidence and update the audit gate.

Source for supplier pad and 3D-origin metadata: **JLCEDA/EasyEDA Official Library** ([JLCEDA](https://lceda.cn/), [EasyEDA](https://easyeda.com)). See `supplier-mappings.json` for package keys, normalized pad centers, transforms, residuals, API request details, and review state. See `candidate/pin1-checks.csv` for expected CAD pin coordinates and the corresponding predicted candidate coordinates.
