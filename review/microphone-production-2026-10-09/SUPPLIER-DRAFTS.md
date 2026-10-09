# Draft supplier messages: nothing here has been sent

These drafts go with `REPORT.md`. Sending any of them, replacing files, or confirming anything on the order needs the user's go-ahead.

Four choices in them are the user's to make. The first two are marked **[decide]** where they appear:

- whether to keep the order and replace the PCB data, or cancel and reorder (Draft 1 assumes keep and replace);
- routed tabs or machine-separated V-cut (Draft 2, item 1);
- the tab windows in Draft 2, item 1. They are my proposal, derived from the keep-outs in `PANELIZATION.md`: clear of MK1, H1 to H4, the H2 slot, bearing regions S1 to S3, the unit fiducials and the J1 edge;
- Draft 2, item 3 asks JLC to shrink the mask opening at the port. The alternative is to design the mask web into the revised footprint, in which case drop that request.

Check the order and item numbers against the live order page before sending; they are copied from the brief.

Coordinates are single-board, top view, origin at the top-left corner, X right, Y down, mm. Values in square brackets are the same points measured from the bottom-left corner with Y up, which is how JLC's CAM job is laid out.

## Draft 1: hold production, we will replace the Gerber data

**English**

> Subject: Order W2026100304598090, PCB Y3-6756809A / PCBA SMT026100263352: please hold, we will replace the Gerber files
>
> Please do not start production, and please do not confirm the production files on our behalf.
>
> We found a design error in our own Gerber data. In the top copper layer, the track from J1 pin 7 touches the ring-shaped ground pad of MK1, which shorts two nets. This is our error, not a CAM error.
>
> We will upload corrected Gerber files. Only the top-copper routing next to MK1 changes. Board size, drilling, BOM and placement file stay the same.
>
> Please tell us how to replace the PCB data for this order, and whether the PCBA part of the order and its reserved components can be kept.

**中文**

> 主题：订单 W2026100304598090，PCB Y3-6756809A / PCBA SMT026100263352：请暂停，我们将更换 Gerber 资料
>
> 请暂不投产，也请不要代我们确认生产稿。
>
> 我们发现自己的 Gerber 资料存在设计错误：顶层线路中，J1 第 7 脚引出的走线与 MK1 的环形接地焊盘相碰，导致两个网络短路。这是我们的设计问题，不是贵司 CAM 的问题。
>
> 我们将重新上传修正后的 Gerber，仅修改 MK1 附近的顶层走线，板子尺寸、钻孔、BOM 和坐标文件均不变。
>
> 请告知如何为该订单更换 PCB 资料，以及 PCBA 订单和已备的元器件能否保留。

## Draft 2: CAM requirements to send with the corrected files

**English**

> Coordinates below are for the single board, top view, measured from its top-left corner: X to the right, Y downward, in mm. Values in square brackets are measured from the bottom-left corner with Y upward.
>
> 1. **Panel: no V-cut.** Please do not V-cut this board. Add the process rails, and connect the board to the rails only with routed slots and break-off tabs (stamp holes). Place tabs only inside these windows: left edge Y 12 to 17 [17 to 22]; right edge Y 7.5 to 12.5 [21.5 to 26.5]; bottom edge X 9 to 13. No tab on the top edge, where connector J1 sits. No tab near the microphone MK1, the locating hole and slot at Y 25, the two holes at Y 30, or the support areas on the bottom side. If JLC separates the boards before delivery, please cut the tabs with the panel supported. Do not snap the boards by hand.
>
> 2. **Solder mask on MK1 pads 1 to 4: make as drawn.** The four rectangular pads of MK1 at (12.50, 22.15), (13.20, 22.15), (12.50, 23.85) and (13.20, 23.85) [(12.50, 11.85), (13.20, 11.85), (12.50, 10.15), (13.20, 10.15)] are solder-mask-defined pads, as the component datasheet requires. Keep the mask opening exactly as in the Gerber: 0.45 × 0.75 mm, smaller than the 0.55 × 0.85 mm copper pad. Do not enlarge the opening to the pad size. In the previous production file these openings were enlarged to 0.565 × 0.865 mm.
>
> 3. **Acoustic hole: keep it open and keep the mask ring.** The Ø0.80 mm NPTH at (14.68, 23.00) [(14.68, 11.00)] must stay unplated, open and unplugged, with no mask ink in the hole. Between the mask opening of this hole and the mask opening of the ring-shaped ground pad, please keep a solder-mask ring at least 0.10 mm wide. In the previous production file the hole's mask opening was Ø1.054 mm, which left only 0.063 mm. Please reduce the mask opening at this hole to about Ø0.95 mm. If that is not possible, tell us before producing.
>
> 4. **Ring-shaped ground pad of MK1.** We accept that copper is kept 0.20 mm from the drilled hole, which gives an inner radius of 0.625 mm. Please make no other change to this pad.
>
> 5. **Unchanged requests.** Do not add an order number or any marking to the board. No silkscreen on the bottom side. The 3.0 × 2.0 mm slot at (26.00, 25.00), the Ø2.00 hole at (4.00, 25.00) and the Ø2.40 holes at (4.00, 30.00) and (26.00, 30.00) are non-plated locating features and must not be changed.

Alternative for item 1 if V-cut is accepted **[decide]**:

> 1. **Panel.** V-cut is acceptable only if JLC separates the boards with a V-cut separating machine before delivery, with the panel supported, and never by hand. The routed slots along the top and bottom edges must run past the V-cut lines so that no remnant is left on the four corners of the board. Please confirm both points.

**中文**

> 以下坐标均为单板坐标，俯视顶面，以单板左上角为原点，X 向右，Y 向下，单位 mm。方括号内为以左下角为原点、Y 向上的坐标。
>
> 1. **拼板：不要 V 割。** 请不要对本板做 V 割（V-CUT）。请加工艺边，单板与工艺边之间只用铣槽加连接位（邮票孔）连接。连接位只能放在以下范围内：左侧板边 Y 12 至 17 [17 至 22]；右侧板边 Y 7.5 至 12.5 [21.5 至 26.5]；下侧板边 X 9 至 13。上侧板边是 J1 连接器的位置，不要放连接位。麦克风 MK1、Y 25 处的定位孔和定位槽、Y 30 处的两个孔以及底面支撑区域附近也不要放连接位。如果由贵司分板后发货，请在拼板有支撑的情况下切断连接位，不要手工掰板。
>
> 2. **MK1 第 1 至 4 脚的阻焊开窗：按文件制作。** MK1 的四个矩形焊盘位于 (12.50, 22.15)、(13.20, 22.15)、(12.50, 23.85)、(13.20, 23.85) [(12.50, 11.85)、(13.20, 11.85)、(12.50, 10.15)、(13.20, 10.15)]，是器件规格书要求的阻焊定义焊盘。阻焊开窗请严格按 Gerber 制作：0.45 × 0.75 mm，小于 0.55 × 0.85 mm 的线路焊盘。请不要把开窗加大到与焊盘等大。上一版生产稿中这四个开窗被加大为 0.565 × 0.865 mm。
>
> 3. **声孔：保持开放，并保留阻焊环。** 位于 (14.68, 23.00) [(14.68, 11.00)] 的 Ø0.80 mm 非金属化孔必须保持无铜、开放、不塞孔，孔内不得有阻焊油墨。该孔的阻焊开窗与环形接地焊盘的阻焊开窗之间，请保留至少 0.10 mm 宽的阻焊环。上一版生产稿中该孔的阻焊开窗为 Ø1.054 mm，阻焊环只剩 0.063 mm。请把该孔的阻焊开窗缩小到约 Ø0.95 mm。如无法做到，请在生产前告知我们。
>
> 4. **MK1 的环形接地焊盘。** 我们接受线路铜皮距钻孔边保持 0.20 mm，即内半径 0.625 mm。除此之外请不要改动该焊盘。
>
> 5. **其他要求不变。** 板上不要加订单编号或任何标记。底面不要丝印。(26.00, 25.00) 处的 3.0 × 2.0 mm 槽孔、(4.00, 25.00) 处的 Ø2.00 孔以及 (4.00, 30.00)、(26.00, 30.00) 处的 Ø2.40 孔均为非金属化定位孔，请不要改动。

第 1 条的备选（如接受 V 割）**[decide]**：

> 1. **拼板。** 只有在贵司出货前用 V 割分板机、在拼板有支撑的情况下分板时，才接受 V 割，不得手工掰板。上、下板边的铣槽需超出 V 割线，保证单板四角不留残料。请确认以上两点。

## Draft 3: process acceptance, for the assembly side

The package reviewed here contains nothing from the assembly side, so these remain open whatever happens to the PCB data.

**English**

> For SMT026100263352, please confirm in writing that the following requirements from our assembly remark are accepted:
>
> 1. Stencil thickness 0.10 mm. The stencil apertures for MK1 follow our paste layer exactly: four 0.40 × 0.65 mm apertures and six ring segments. No global reduction, and the six ring segments are not merged.
> 2. No-clean solder paste. After MK1 is mounted: no washing, no ultrasonic cleaning and no compressed air on the boards.
> 3. Nothing applies vacuum to, presses on or permanently covers the hole at (14.68, 23.00) from the bottom side.
> 4. Lead-free reflow within the microphone's limits: peak temperature not above 260 °C, 60 to 150 seconds above 217 °C, one reflow pass only.
> 5. Please state the depaneling method, and whether the hole is protected during depaneling.

**中文**

> 请就 SMT026100263352 书面确认接受我们贴片备注中的以下要求：
>
> 1. 钢网厚度 0.10 mm。MK1 的钢网开孔严格按我们的锡膏层文件制作：四个 0.40 × 0.65 mm 开孔和六段环形开孔。不要整体缩小，也不要把六段环形开孔合并。
> 2. 使用免清洗锡膏。MK1 贴装后，不得水洗、不得超声波清洗、不得用压缩空气吹板。
> 3. 不得从底面对 (14.68, 23.00) 处的孔抽真空、顶压或永久封堵。
> 4. 无铅回流焊需在麦克风的规格范围内：峰值温度不超过 260 °C，217 °C 以上 60 至 150 秒，只过一次回流焊。
> 5. 请说明分板方式，以及分板时是否保护该孔。
