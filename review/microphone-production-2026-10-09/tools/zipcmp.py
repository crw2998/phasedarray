"""Compare two zip archives entry-by-entry (bytes), and extract each to its own dir."""
import sys, zipfile, hashlib, os
a, b, outa, outb = sys.argv[1:5]
def load(p, out):
    d = {}
    out = os.path.realpath(out); os.makedirs(out, exist_ok=True)
    with zipfile.ZipFile(p) as z:
        for i in z.infolist():
            if i.is_dir(): continue
            data = z.read(i)
            d[i.filename] = (len(data), hashlib.sha256(data).hexdigest(), i.date_time, data)
            t = os.path.realpath(os.path.join(out, i.filename))
            assert t.startswith(out + os.sep), i.filename
            os.makedirs(os.path.dirname(t), exist_ok=True)
            open(t, 'wb').write(data)
    return d
A, B = load(a, outa), load(b, outb)
print(f"A = {a}\nB = {b}\n")
print(f"{'entry':44} {'A size':>8} {'B size':>8}  result")
same = True
for n in sorted(set(A) | set(B)):
    x, y = A.get(n), B.get(n)
    if x and y:
        if x[1] == y[1]: r = "IDENTICAL bytes  " + x[1][:16]
        else:
            same = False
            # tolerate line-ending-only differences
            r = "DIFFERENT" + (" (identical after CRLF->LF)" if x[3].replace(b'\r\n', b'\n') == y[3].replace(b'\r\n', b'\n') else "")
    else:
        same = False; r = "ONLY IN " + ("A" if x else "B")
    print(f"{n:44} {x[0] if x else '-':>8} {y[0] if y else '-':>8}  {r}")
print("\nALL ENTRIES BYTE-IDENTICAL:", same and set(A) == set(B))
print("A entry timestamps:", sorted({v[2] for v in A.values()}))
print("B entry timestamps:", sorted({v[2] for v in B.values()}))
