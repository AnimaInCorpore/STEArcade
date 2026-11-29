"""Verify the Zaxxon (set 1, rev D) files in assets/roms/zaxxon.zip (docs/rom_manifest.json) and unpack them to
assets/roms/extracted/zaxxon/ (engine/roms.py), with MAME's names: build/zaxxon/mame_roms/ can serve a MAME run."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "engine"))
from roms import extract, mame_folder

if __name__ == "__main__":
    extract("zaxxon", "zaxxon.zip")
    print("MAME rompath:", mame_folder("zaxxon"))
