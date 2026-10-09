"""Hash every member of the supplier package (outer zip, the YG zip, the ODB++ .tgz and the .ddw 7z) without extracting to disk."""
import sys, io, hashlib, zipfile, tarfile
src = sys.argv[1]
def h(b): return hashlib.sha256(b).hexdigest()
raw = open(src, "rb").read()
print(f"{h(raw)}  {len(raw):>9}  <supplier package as received>")
z = zipfile.ZipFile(io.BytesIO(raw))
for i in z.infolist():
    if i.is_dir(): continue
    b = z.read(i)
    print(f"{h(b)}  {len(b):>9}  {i.filename}   (zip entry time {'%04d-%02d-%02d %02d:%02d:%02d' % i.date_time})")
    if i.filename.lower().endswith(".zip"):
        for j in zipfile.ZipFile(io.BytesIO(b)).infolist():
            c = zipfile.ZipFile(io.BytesIO(b)).read(j)
            print(f"{h(c)}  {len(c):>9}      {i.filename} :: {j.filename}")
    elif i.filename.lower().endswith(".tgz"):
        with tarfile.open(fileobj=io.BytesIO(b)) as t:
            for m in t.getmembers():
                if m.isfile():
                    c = t.extractfile(m).read()
                    print(f"{h(c)}  {len(c):>9}      {i.filename} :: {m.name}")
    elif i.filename.lower().endswith(".ddw"):
        try:
            import py7zr
            class Mem(py7zr.io.Py7zIO):
                def __init__(s): s.b = io.BytesIO()
                def write(s, d): return s.b.write(d)
                def read(s, size=None): return b""
                def seek(s, o, w=0): return s.b.seek(o, w)
                def flush(s): pass
                def size(s): return s.b.getbuffer().nbytes
            class Fac(py7zr.io.WriterFactory):
                def __init__(s): s.f = {}
                def create(s, name):
                    m = Mem(); s.f[name] = m; return m
            fac = Fac()
            with py7zr.SevenZipFile(io.BytesIO(b)) as a: a.extractall(factory=fac)
            for name in sorted(fac.f):
                c = fac.f[name].b.getvalue()
                print(f"{h(c)}  {len(c):>9}      {i.filename} :: {name}")
        except ImportError:
            print("      (py7zr not installed: .ddw members not listed)")
