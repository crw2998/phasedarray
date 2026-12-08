"""Check the archive prepared for upload against the reviewed D2 archive.  Read-only.

    upload_archive_check.py REPO_ROOT

Compares jlcpcb/module-D2-upload/mic-module-D2-upload.zip member by member with
jlcpcb/module-D2/mic-module-D2-gerbers.zip, checks its manifest, the notes file encoding and the length
of the text written for JLC's 1000-character box.
"""
import sys, os, json, hashlib, zipfile
root = sys.argv[1]
up = os.path.join(root, "jlcpcb/module-D2-upload")
new_zip, old_zip = os.path.join(up, "mic-module-D2-upload.zip"), os.path.join(root, "jlcpcb/module-D2/mic-module-D2-gerbers.zip")
sha = lambda b: hashlib.sha256(b).hexdigest()
rd = lambda p: open(p, "rb").read()
man = json.load(open(os.path.join(up, "SHA256.json")))
released = json.load(open(os.path.join(root, "jlcpcb/module-D2/SHA256.json")))
print(f"upload archive jlcpcb/module-D2-upload/mic-module-D2-upload.zip: {os.path.getsize(new_zip)} bytes, SHA-256 {sha(rd(new_zip))}")
print(f"   matches its manifest: {sha(rd(new_zip)) == man['archive_sha256']}")
print(f"reviewed archive jlcpcb/module-D2/mic-module-D2-gerbers.zip: SHA-256 {sha(rd(old_zip))}; still the released one: {sha(rd(old_zip)) == released['gerber_zip_sha256']}")
with zipfile.ZipFile(new_zip) as n, zipfile.ZipFile(old_zip) as o:
    print(f"\n{len(n.namelist())} members, CRC test {'ok' if n.testzip() is None else 'FAILED'}, flat: {all('/' not in x for x in n.namelist())}")
    same = 0
    for name in n.namelist():
        if name in o.namelist():
            ok = n.read(name) == o.read(name)
            same += ok
            print(f"   {name:34} {'identical to the reviewed archive' if ok else 'DIFFERENT FROM THE REVIEWED ARCHIVE'}")
        else:
            print(f"   {name:34} new member, {n.getinfo(name).file_size} bytes")
    for name in o.namelist():
        if name not in n.namelist():
            print(f"   {name:34} left out")
    print(f"fabrication members identical: {same} of 12")
    notes = n.read("PRODUCTION-NOTES.txt")
text = notes.decode("utf-8-sig")
print(f"\nPRODUCTION-NOTES.txt: identical to the copy in the folder: {notes == rd(os.path.join(up, 'PRODUCTION-NOTES.txt'))}; valid UTF-8 with byte-order mark: {notes[:3] == bytes([0xEF, 0xBB, 0xBF])}; "
      f"CRLF line endings only: {notes.count(bytes([13, 10])) == notes.count(bytes([10]))}; {len(text.splitlines())} lines")
note = open(os.path.join(up, "JLC-NOTE-1000.txt"), encoding="ascii").read()
print(f"JLC-NOTE-1000.txt: {len(note)} characters; {len(note) + note.count(chr(10))} if each line break counts as two; ASCII only; trailing line break: {note.endswith(chr(10))}; "
      f"names the notes file: {'PRODUCTION-NOTES.txt' in note}")
