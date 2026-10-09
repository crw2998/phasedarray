"""Build the D2 upload archive with a plain-language notes file.

    build_upload_zip.py REPO_ROOT

Takes the twelve fabrication members of the verified archive jlcpcb/module-D2/mic-module-D2-gerbers.zip
unchanged, byte for byte and with their original names and timestamps, leaves out REPLACEMENT-NOTES.txt,
and adds jlcpcb/module-D2-upload/PRODUCTION-NOTES.txt.  Writes the new archive and a manifest into
jlcpcb/module-D2-upload/.  Nothing under jlcpcb/module-D2/ is modified.
"""
import sys, os, json, hashlib, zipfile

root = sys.argv[1]
src_zip = os.path.join(root, "jlcpcb/module-D2/mic-module-D2-gerbers.zip")
out_dir = os.path.join(root, "jlcpcb/module-D2-upload")
out_zip = os.path.join(out_dir, "mic-module-D2-upload.zip")
notes = os.path.join(out_dir, "PRODUCTION-NOTES.txt")
DROP = "REPLACEMENT-NOTES.txt"
NOTES_TIME = (2026, 10, 9, 14, 0, 0)          # fixed, so the archive is reproducible
sha = lambda b: hashlib.sha256(b).hexdigest()

released = json.load(open(os.path.join(root, "jlcpcb/module-D2/SHA256.json")))
assert sha(open(src_zip, "rb").read()) == released["gerber_zip_sha256"], "source archive is not the released D2 archive"

members = {}
with zipfile.ZipFile(src_zip) as zin, zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zout:
    for info in zin.infolist():
        if info.filename == DROP:
            continue
        data = zin.read(info)
        new = zipfile.ZipInfo(info.filename, date_time=info.date_time)
        new.compress_type = zipfile.ZIP_DEFLATED
        new.external_attr = info.external_attr
        zout.writestr(new, data, compresslevel=9)
        members[info.filename] = sha(data)
    note_bytes = open(notes, "rb").read()
    note_bytes.decode("utf-8-sig")              # must be valid UTF-8
    ni = zipfile.ZipInfo("PRODUCTION-NOTES.txt", date_time=NOTES_TIME)
    ni.compress_type = zipfile.ZIP_DEFLATED
    ni.external_attr = 0o644 << 16
    zout.writestr(ni, note_bytes, compresslevel=9)
    members["PRODUCTION-NOTES.txt"] = sha(note_bytes)

# verify the result against the released archive, member by member
with zipfile.ZipFile(src_zip) as a, zipfile.ZipFile(out_zip) as b:
    assert b.testzip() is None
    an = [i.filename for i in a.infolist() if i.filename != DROP]
    bn = [i.filename for i in b.infolist() if i.filename != "PRODUCTION-NOTES.txt"]
    assert an == bn and len(bn) == 12, (an, bn)
    for n in bn:
        assert a.read(n) == b.read(n), n
    assert DROP not in b.namelist()
    for n in bn:                                 # and against the released per-file hashes
        key = "fabrication/" + n.replace("mic-module-D2-", "mic-module-")
        if not n.endswith(".gbrjob"):
            assert released["files"][key] == sha(b.read(n)), n
note = open(os.path.join(out_dir, "JLC-NOTE-1000.txt"), encoding="ascii").read()
manifest = {
    "archive": "mic-module-D2-upload.zip",
    "archive_sha256": sha(open(out_zip, "rb").read()),
    "archive_bytes": os.path.getsize(out_zip),
    "built_from": "jlcpcb/module-D2/mic-module-D2-gerbers.zip",
    "built_from_sha256": released["gerber_zip_sha256"],
    "source_board_sha256": released["board_sha256"],
    "fabrication_members_identical_to_released_archive": 12,
    "member_removed": DROP,
    "member_added": "PRODUCTION-NOTES.txt",
    "members": members,
    "note_for_text_box": {"file": "JLC-NOTE-1000.txt", "characters": len(note),
                          "characters_if_line_breaks_count_twice": len(note.replace("\n", "\r\n")),
                          "sha256": sha(note.encode("ascii"))},
    "uploaded": False,
}
json.dump(manifest, open(os.path.join(out_dir, "SHA256.json"), "w"), indent=2)
open(os.path.join(out_dir, "SHA256.json"), "a").write("\n")
print(json.dumps({k: manifest[k] for k in ("archive", "archive_bytes", "archive_sha256", "fabrication_members_identical_to_released_archive")}, indent=1))
print("note:", manifest["note_for_text_box"]["characters"], "characters")
