# Microphone D2: archive prepared for upload, 2026-10-09

`mic-module-D2-upload.zip` is the D2 fabrication data with a plain-language notes file. It was made at the user's request because the notes in the released archive read too harshly, and because JLC's text box for rejecting a production file holds only 1000 characters.

- **Same fabrication data.** The twelve Gerber, drill and job members are byte-identical to `jlcpcb/module-D2/mic-module-D2-gerbers.zip` (SHA-256 `bd1d2843…0c00c`), which was reviewed in `review/microphone-D2-gerbers-2026-10-09/REPORT.md`. That archive and everything else under `jlcpcb/module-D2/` are unchanged.
- **Different notes file.** `REPLACEMENT-NOTES.txt` is left out. `PRODUCTION-NOTES.txt` is added: Chinese first, then English, UTF-8 with a byte-order mark and Windows line endings so that it opens correctly in Notepad. Its first lines say that the English governs if the two languages differ.
- **Text for the box.** `JLC-NOTE-1000.txt` is 956 characters, plain ASCII, with no trailing line break. It carries all three requests itself and points to `PRODUCTION-NOTES.txt` for details. JLC's ordering instructions say notes inside a ZIP are disregarded, so nothing should depend on the notes file being opened.

`SHA256.json` lists the archive hash and every member. Rebuild with `review/microphone-D2-gerbers-2026-10-09/tools/build_upload_zip.py <repo root>`; the result is reproducible. The check of the built archive is `review/microphone-D2-gerbers-2026-10-09/evidence/14-upload-archive-check.txt`.

Nothing here has been uploaded or sent. If this archive is the one uploaded, record that here.
