"""D2 upload archive: contents, hashes, consistency with the repository, and what differs from the D1 upload.

    package_check.py REPO_ROOT D1_EXTRACTED_DIR D2_EXTRACTED_DIR
"""
import sys, os, json, hashlib, zipfile
root, d1, d2 = sys.argv[1:4]
sha = lambda b: hashlib.sha256(b).hexdigest()
rd = lambda p: open(p, "rb").read()
zpath = os.path.join(root, "jlcpcb/module-D2/mic-module-D2-gerbers.zip")
fab = os.path.join(root, "jlcpcb/module-D2/fabrication")
man = json.load(open(os.path.join(root, "jlcpcb/module-D2/SHA256.json")))
VOLATILE = (b"%TF.CreationDate", b"G04 Created by", b"%TF.ProjectId", b"; DRILL file", b"; #@! TF.CreationDate")
strip = lambda b: [l for l in b.replace(b"\r\n", b"\n").split(b"\n") if not l.startswith(VOLATILE)]

print(f"upload archive: jlcpcb/module-D2/mic-module-D2-gerbers.zip, {os.path.getsize(zpath)} bytes, SHA-256 {sha(rd(zpath))}")
print(f"   matches SHA256.json gerber_zip_sha256: {sha(rd(zpath)) == man['gerber_zip_sha256']}")
board = os.path.join(root, man["source_board"])
print(f"source board {man['source_board']}: SHA-256 {sha(rd(board))}; matches SHA256.json: {sha(rd(board)) == man['board_sha256']}")
bad = [k for k, v in man["files"].items() if sha(rd(os.path.join(root, "jlcpcb/module-D2", k))) != v]
print(f"SHA256.json: {len(man['files'])} listed files, mismatches: {bad or 'none'}")
with zipfile.ZipFile(zpath) as z:
    infos = z.infolist()
    print(f"\n{len(infos)} archive members (flat: {all('/' not in i.filename for i in infos)}, CRC test: {'ok' if z.testzip() is None else 'FAILED'}):")
    for i in infos:
        data = z.read(i)
        twin = os.path.join(fab, i.filename.replace("mic-module-D2-", "mic-module-"))
        if os.path.exists(twin):
            rel = "identical to fabrication/" if rd(twin) == data else ("fabrication/ copy with member names rewritten" if i.filename.endswith(".gbrjob") and rd(twin).replace(b"mic-module-", b"mic-module-D2-") == data else "DIFFERS from fabrication/")
        else:
            rel = "not a fabrication file (free-text notes)"
        print(f"   {i.filename:34} {i.file_size:6d} bytes  {sha(data)[:16]}  {rel}")

print("\nD2 against the D1 upload, file by file (date and project-id header lines ignored):")
for f in sorted(os.listdir(d1)):
    g = f.replace("mic-module-D1-", "mic-module-D2-")
    if f.endswith(".gbrjob"):
        continue
    a, b = strip(rd(os.path.join(d1, f))), strip(rd(os.path.join(d2, g)))
    print(f"   {g:34} {'UNCHANGED: every data line identical to D1' if a == b else f'CHANGED ({len(a)} -> {len(b)} data lines)'}")
extra = sorted(set(os.listdir(d2)) - {f.replace('mic-module-D1-', 'mic-module-D2-') for f in os.listdir(d1)})
print("members with no D1 counterpart:", extra or "none")
