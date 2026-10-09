# Draft PCB Remark for the D2 upload: nothing here has been sent

JLC disregards notes inside the Gerber ZIP, so the requirements have to be entered in the PCB Remark field when the D2 files are uploaded, and repeated to support when the file replacement is requested. Entering or sending this needs the user's go-ahead.

This is a short version of Draft 2 in `review/microphone-production-2026-10-09/SUPPLIER-DRAFTS.md`, which has the full wording, the tab windows and the V-cut alternative. Three choices in it are the user's: no V-cut versus machine-separated V-cut, asking JLC to shrink the hole's mask opening versus designing the mask ring into the footprint, and whether to keep "no order number".

Coordinates are for the single board, top view, origin at the top-left corner, X right, Y down, mm. That is the convention the D1 remark used, and JLC located the hole correctly from it.

I could not check whether the remark field has a length limit. After pasting, confirm that the whole text is still there.

## 中文

> 贴片订单，请按以下要求制作，生产稿需我方确认：
> 1. 拼板：不要 V 割（V-CUT）。请加工艺边，单板与工艺边只用铣槽加邮票孔连接。上侧板边（J1 连接器）不放连接位；MK1、定位孔和槽孔附近不放连接位。
> 2. MK1 第 1–4 脚是阻焊定义焊盘（SMD pad，阻焊开窗小于焊盘）。阻焊开窗严格按 Gerber 制作：0.45 × 0.75 mm，焊盘铜皮 0.55 × 0.85 mm。请不要加大开窗。
> 3. X14.68 / Y23.00 处的 0.80 mm 非金属化孔是声孔：不镀铜，保持开放，不塞孔，孔内不得有油墨。该孔的阻焊开窗请做成约 Ø0.95 mm，使孔与环形接地焊盘之间保留至少 0.10 mm 宽的阻焊环。如做不到，请在生产前告知。
> 4. 定位孔、3.0 × 2.0 mm 槽孔和环形接地焊盘不要改动。板上不加客编。

## English

> PCBA order. Please make as follows and send the production file for our confirmation.
> 1. Panel: NO V-CUT. Add process rails and connect the board to them with routed slots and stamp-hole tabs only. No tab on the top edge (connector J1), and none near MK1, the locating holes or the slot.
> 2. MK1 pads 1 to 4 are solder-mask-defined pads (mask opening smaller than the pad). Keep the mask openings exactly as in the Gerber: 0.45 × 0.75 mm on 0.55 × 0.85 mm copper. Do not enlarge them.
> 3. The 0.80 mm NPTH at X14.68 / Y23.00 is an acoustic hole: non-plated, open, not plugged, no mask ink in the hole. Make the mask opening at this hole about Ø0.95 mm, so that a mask ring at least 0.10 mm wide stays between the hole and the ring-shaped ground pad. If this is not possible, tell us before production.
> 4. Do not change the locating holes, the 3.0 × 2.0 mm slot or the ring-shaped ground pad. No order number on the board.
