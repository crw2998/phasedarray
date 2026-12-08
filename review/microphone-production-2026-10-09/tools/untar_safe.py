import sys, tarfile, os
src, dst = sys.argv[1], os.path.realpath(sys.argv[2])
os.makedirs(dst, exist_ok=True)
with open(src, 'rb') as f: head = f.read(8)
print("magic:", head.hex())
with tarfile.open(src) as t:
    members = t.getmembers()
    for m in members:
        kind = 'd' if m.isdir() else ('f' if m.isfile() else '?' + str(m.type))
        print(f"{kind} {m.size:>9}  {m.name}")
    safe = [m for m in members if (m.isfile() or m.isdir())]
    t.extractall(dst, members=safe, filter='data')
print("extracted", len(safe), "of", len(members))
