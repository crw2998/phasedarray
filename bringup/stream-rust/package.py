#!/usr/bin/env python3
"""Package the compiled ESP32-S3 Rust ELF and matching flash images."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib
import zipfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-dir", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    target = (args.target_dir or Path(os.environ.get("CARGO_TARGET_DIR", root / "target"))).resolve()
    release = target / "xtensa-esp32s3-espidf" / "release"
    elf = release / "array-stream-rust"
    if not elf.is_file():
        parser.error("Build the Rust release ELF first with python build.py")
    candidates = list((release / "build").glob("esp-idf-sys-*/out/build/config/sdkconfig.json"))
    matching = [p for p in candidates if json.loads(p.read_text()).get("LWIP_TCP_SND_BUF_DEFAULT") == 115200]
    if len(matching) != 1:
        parser.error("Cannot identify a unique SDK build with the Rust network settings")
    sdk = matching[0].parents[1]
    subprocess.run(["cmake", "--build", str(sdk), "--target", "bootloader", "partition_table"], check=True)
    version = tomllib.loads((root / "Cargo.toml").read_text())["package"]["version"]
    name = f"array-stream-rust-v{version}"
    directory = root / "dist" / name
    directory.mkdir(parents=True, exist_ok=True)
    shutil.copy2(elf, directory / "array-stream-rust.elf")
    for source, filename in ((sdk / "bootloader/bootloader.bin", "bootloader.bin"),
                             (sdk / "partition_table/partition-table.bin", "partition-table.bin"),
                             (root / "flash.py", "flash.py"), (root / "README.txt", "README.txt")):
        shutil.copy2(source, directory / filename)
    subprocess.run([sys.executable, "-m", "esptool", "--chip", "esp32s3", "elf2image", "--flash_mode", "dio",
                    "--flash_freq", "80m", "--flash_size", "16MB", "--elf-sha256-offset", "0xb0", "-o", str(directory / "array-stream-rust.bin"), str(elf)], check=True)
    if (directory / "array-stream-rust.bin").stat().st_size > 3 * 1024**2:
        parser.error("Rust app exceeds its 3 MiB partition")
    images = []
    for offset, filename in (("0x0", "bootloader.bin"), ("0x8000", "partition-table.bin"), ("0x10000", "array-stream-rust.bin")):
        data = (directory / filename).read_bytes()
        images.append({"offset":offset, "filename":filename, "sha256":hashlib.sha256(data).hexdigest(), "bytes":len(data)})
    manifest = {"project":"array-stream-rust", "version":version, "target":"esp32s3", "flash_size":"16MB",
                "source_commit":subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
                "built_at":datetime.now(timezone.utc).isoformat(), "images":images,
                "elf_sha256":hashlib.sha256(elf.read_bytes()).hexdigest()}
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    subprocess.run([sys.executable, str(directory / "flash.py"), "--verify-only"], check=True)
    archive = root / "dist" / (name + ".zip")
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as destination:
        for path in sorted(directory.iterdir()):
            destination.write(path, name + "/" + path.name)
    print(json.dumps({"archive":str(archive), "bytes":archive.stat().st_size,
                      "sha256":hashlib.sha256(archive.read_bytes()).hexdigest(), "images":images}, indent=2))


if __name__ == "__main__":
    main()
