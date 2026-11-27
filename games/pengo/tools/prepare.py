"""Verify the Pengo files in assets/roms/pengo.zip (docs/rom_manifest.json: MAME's set `pengo`, "Pengo (World, not
encrypted, rev A)") and unpack them to assets/roms/extracted/pengo/ (engine/roms.py), with MAME's names, so
build/pengo/mame_roms/ can serve a MAME run.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "engine"))
from roms import extract, mame_folder

if __name__ == "__main__":
    extract("pengo", "pengo.zip")
    print("MAME rompath:", mame_folder("pengo"))
