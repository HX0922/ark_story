#!/usr/bin/env python3
"""Extract Arknights story text from game data into readable format.

Usage:
    python extract_story.py [--data DATA_DIR] [--output OUTPUT_DIR]
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from config import DATA_DIR, OUTPUT_DIR
from scripts.stories import extract_stories
from scripts.archives import extract_archives


def main():
    parser = argparse.ArgumentParser(description="Extract Arknights story text")
    parser.add_argument("--data", type=Path, default=DATA_DIR)
    parser.add_argument("--output", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args()

    data_dir = args.data
    output_dir = args.output

    if output_dir.exists():
        try:
            shutil.rmtree(output_dir)
        except PermissionError:
            print("  (warning: could not fully clear output)")
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"Data: {data_dir}")
    print(f"Output: {output_dir}\n")

    print("=== 剧情故事 ===")
    extract_stories(data_dir, output_dir)

    print("\n=== 干员档案 ===")
    extract_archives(data_dir, output_dir)

    print("\n=== 合集版 ===")
    subprocess.run([sys.executable, str(Path(__file__).parent / "scripts" / "collect.py"),
                    "--overview", str(output_dir / "剧情一览"),
                    "--output", str(output_dir / "合集版")])

    print(f"\nDone: {output_dir}")


if __name__ == "__main__":
    main()
