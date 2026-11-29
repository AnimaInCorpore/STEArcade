"""Verify the Lady Bug (Universal) files in assets/roms/ladybug.zip (docs/rom_manifest.json) and unpack them to
assets/roms/extracted/ladybug/ (engine/roms.py), with MAME's names: build/ladybug/mame_roms/ can serve a MAME run."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "engine"))
from roms import extract, mame_folder

if __name__ == "__main__":
    extract("ladybug", "ladybug.zip")
    print("MAME rompath:", mame_folder("ladybug"))
