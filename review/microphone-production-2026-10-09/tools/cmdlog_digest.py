import sys, re, json
t = open(sys.argv[1], "rb").read().decode("gb18030")
blocks = re.split(r"\n\s*\n", t)
skip = {"gkl_view_all", "gkl_hidden_topwindow", "cam_load_common_command_page", "gkl_single_sel", "gkl_zoom", "gkl_pan"}
out = []
for b in blocks:
    m = re.search(r"^(\S+ \S+)\s+command:(\S+)", b, re.M)
    if m:
        cmd = m.group(2)
        if cmd in skip: continue
        lay = re.search(r"work affect layers in this command:([^\n]*)", b)
        par = re.search(r"command param:(.*)", b, re.S)
        p = re.sub(r"\s+", " ", par.group(1)).strip() if par else ""
        out.append(f"{m.group(1)[11:]} {cmd:38} layers={lay.group(1).strip(',') if lay else '':28} {p[:260]}")
    else:
        m = re.search(r"^(\S+ \S+)\s+(\S+)---work layer:([^,\n]*),?params:(.*)", b, re.S | re.M)
        if m:
            p = re.sub(r"\s+", " ", m.group(4)).strip()
            out.append(f"{m.group(1)[11:]} {m.group(2):38} layers={m.group(3):28} {p[:260]}")
        elif b.strip():
            out.append("   ?? " + re.sub(r"\s+", " ", b.strip())[:200])
print("\n".join(out))
# full parameters of the steps the review relies on
import json as _json
print("\n=== full parameters of key steps ===")
seen = set()
for b in blocks:
    m = re.search(r"command:(\S+)", b)
    if not m or m.group(1) not in ("cam_rect_pcs2set", "script_soldermask_neckfill_viewport", "plugin_semi_auto_add_smt_qrcode_pad", "cam_manual_clip_features_apply", "cam_copy_feature_other"):
        continue
    par = re.search(r"command param:(.*)", b, re.S)
    p = par.group(1).strip() if par else ""
    try:
        p = _json.dumps(_json.loads(p), ensure_ascii=False, sort_keys=True)
    except Exception:
        p = re.sub(r"\s+", " ", p)
    if (m.group(1), p) in seen: continue
    seen.add((m.group(1), p))
    print(f"{m.group(1)}: {p}")
