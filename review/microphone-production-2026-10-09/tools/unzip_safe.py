import sys, zipfile, os
src, dst = sys.argv[1], sys.argv[2]
dst = os.path.realpath(dst)
with zipfile.ZipFile(src) as z:
    for i in z.infolist():
        print(f"{i.file_size:>10}  {i.date_time}  {i.filename}")
        target = os.path.realpath(os.path.join(dst, i.filename))
        if not (target == dst or target.startswith(dst + os.sep)):
            print("  !! SKIPPING path-traversal entry", i.filename); continue
        if i.is_dir():
            os.makedirs(target, exist_ok=True); continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with z.open(i) as f, open(target, "wb") as o:
            o.write(f.read())
