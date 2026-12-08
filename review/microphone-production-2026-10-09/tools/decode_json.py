import sys, json, datetime
raw = open(sys.argv[1], 'rb').read()
for enc in ('utf-8', 'gb18030'):
    try:
        txt = raw.decode(enc); print("decoded as", enc); break
    except UnicodeDecodeError as e:
        print("not", enc, e)
d = json.loads(txt)
for k, v in d.items():
    if k in ('accountDate', 'achieveTime'):
        print(f"{k}: {v}  -> {datetime.datetime.fromtimestamp(v/1000, datetime.UTC).isoformat()} UTC")
    elif k == 'orderRemark':
        print("orderRemark:"); print("   " + v.replace("\n", "\n   "))
    else:
        print(f"{k}: {json.dumps(v, ensure_ascii=False)}")
open(sys.argv[2], 'w', encoding='utf-8').write(json.dumps(d, ensure_ascii=False, indent=2))
