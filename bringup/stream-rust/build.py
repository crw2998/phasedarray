#!/usr/bin/env python3
"""Build pinned Rust/ESP-IDF firmware with a portable custom partition path."""
import argparse
import json
import os
from pathlib import Path
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--toolchain", default="esp")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    generated = root / ".build"
    generated.mkdir(exist_ok=True)
    # esp-idf-sys builds a generated CMake project outside the crate. Relative
    # partition filenames would resolve there. Regenerate only our managed
    # sdkconfig from the committed defaults and the current absolute filename.
    settings = (root / "sdkconfig.defaults").read_text()
    settings += "\nCONFIG_PARTITION_TABLE_CUSTOM_FILENAME=" + json.dumps(str(root / "partitions.csv")) + "\n"
    sdkconfig = generated / "sdkconfig"
    if not sdkconfig.exists() or sdkconfig.read_text() != settings:
        sdkconfig.write_text(settings)
    env = os.environ.copy()
    env["ESP_IDF_SDKCONFIG"] = str(sdkconfig)
    env["CARGO_WORKSPACE_DIR"] = str(root)
    subprocess.run(["cargo", "+" + args.toolchain, "build", "--release", "--locked"], cwd=root, env=env, check=True)


if __name__ == "__main__":
    main()
