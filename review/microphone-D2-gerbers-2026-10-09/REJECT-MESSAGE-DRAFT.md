# Draft message for rejecting the D1 production file: nothing here has been sent

A plain-language replacement for `jlcpcb/module-D2/REPLACEMENT-NOTES.txt`, written for the text box JLC shows when a production file is rejected. Submitting it is the user's action.

It keeps the same requests as the notes file. Left out because the confirmation step already covers them or they are in the uploaded files: the MK1 placement coordinates, "return the panel drawing", "no coating" and the statement that no payment or release is authorized. The mask-ring item is now a specific request with room for JLC to propose something else. Added: the question of how to replace the Gerber, and a request to wait for the corrected file.

The English text uses plain ASCII only. The Chinese text says the same thing.

JLC's text box turned out to hold 1000 characters, and the English text below is 1,732. A 956-character version is in `jlcpcb/module-D2-upload/JLC-NOTE-1000.txt`. The full text below, slightly expanded, is the notes file inside `jlcpcb/module-D2-upload/mic-module-D2-upload.zip`.

## English

```
Thank you for preparing the production file. We cannot confirm it yet, because we found a mistake in our own Gerber file. We are sorry for the trouble.

The mistake is ours: on the top copper layer, the track from J1 pin 7 touches the ring-shaped ground pad of MK1, so two nets are shorted. We have a corrected Gerber file ready. Only the top copper layer changes. The board size, holes, solder mask, paste layer, BOM and placement file stay the same. Could you please tell us how to replace the Gerber file for this order? Please wait for the corrected file before you make a new production file.

When you make the new production file, we would be grateful for three changes:

1. No V-cut, please. This production file has V-cut on the two long edges. Please join the board to the rails with routed slots and stamp holes, with the tabs away from connector J1, microphone MK1 and the locating holes. Please do not break the boards off by hand.

2. MK1 pads 1 to 4 are solder-mask-defined pads. Please keep their solder mask openings as in our Gerber: 0.45 x 0.75 mm. In this production file they became 0.565 x 0.865 mm.

3. Around the 0.80 mm non-plated hole at X14.68 / Y23.00 (the microphone sound hole), the solder mask ring is only 0.063 mm wide. Could you make the solder mask opening at this hole about 0.95 mm in diameter, so that the ring is at least 0.10 mm wide? If this is not possible, please tell us what you suggest. Please keep the hole non-plated and open, as it is now.

Our assembly requests stay the same: a 0.10 mm stencil made from our paste layer, no washing after assembly, and no vacuum on the microphone sound hole.

We will check the new production file as soon as we receive it. Thank you for your help.
```

## 中文

```
感谢贵司制作生产稿。由于我们在自己的 Gerber 文件中发现了一处错误，这份生产稿暂时无法确认，给您添麻烦了。

问题在我们一方：顶层线路中，J1 第 7 脚的走线碰到了 MK1 的环形接地焊盘，造成两个网络短路。我们已准备好修正后的 Gerber 文件，只有顶层线路有改动，板子尺寸、孔、阻焊、锡膏层、BOM 和坐标文件都不变。请问这个订单应如何更换 Gerber 文件？请等收到修正后的文件再制作新的生产稿。

制作新的生产稿时，希望能帮忙调整以下三点：

1. 请不要 V 割。这份生产稿在两条长边上用了 V 割。请用铣槽加邮票孔把单板连接到工艺边，连接位请避开 J1 连接器、麦克风 MK1 和定位孔。请不要手工掰板。

2. MK1 第 1 至 4 脚是阻焊定义焊盘，阻焊开窗请按我们的 Gerber 保持 0.45 x 0.75 mm。这份生产稿中开窗变成了 0.565 x 0.865 mm。

3. X14.68 / Y23.00 处的 0.80 mm 非金属化孔（麦克风声孔）周围，阻焊桥只有 0.063 mm 宽。能否把该孔的阻焊开窗做成直径约 0.95 mm，使阻焊桥至少有 0.10 mm 宽？如果做不到，请告诉我们贵司的建议。这个孔请和现在一样保持非金属化、不塞孔。

贴片方面的要求不变：钢网厚度 0.10 mm 并按我们的锡膏层制作，焊接后请勿清洗，不要对麦克风声孔抽真空。

收到新的生产稿后我们会尽快核对。谢谢！
```
