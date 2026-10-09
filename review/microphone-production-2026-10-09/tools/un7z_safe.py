"""Extract a 7z archive whose members use absolute-style names, without trusting any member path."""
import sys, os, io, re, py7zr
src, dst = sys.argv[1], os.path.realpath(sys.argv[2])
os.makedirs(dst, exist_ok=True)

class MemIO(py7zr.io.Py7zIO):
    def __init__(self): self.b = io.BytesIO()
    def write(self, s): return self.b.write(s)
    def read(self, size=None): return b""
    def seek(self, offset, whence=0): return self.b.seek(offset, whence)
    def flush(self): pass
    def size(self): return self.b.getbuffer().nbytes

class Factory(py7zr.io.WriterFactory):
    def __init__(self): self.files = {}
    def create(self, filename):
        m = MemIO(); self.files[filename] = m; return m

with py7zr.SevenZipFile(src, mode="r") as z:
    fac = Factory()
    z.extractall(factory=fac)
n = 0
for name, m in fac.files.items():
    rel = name.replace("\\", "/").lstrip("/")
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts) or not parts:
        print("skip unsafe member", repr(name)); continue
    parts = [re.sub(r"[^A-Za-z0-9._+\-$]", "_", p) for p in parts]
    out = os.path.realpath(os.path.join(dst, *parts))
    assert out.startswith(dst + os.sep)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "wb") as f: f.write(m.b.getvalue())
    n += 1
print("extracted", n, "members into", dst)
