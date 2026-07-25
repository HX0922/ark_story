#!/usr/bin/env python3
"""Package output/ into dist/ as zip archives."""
import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import OUTPUT_DIR

DIST_DIR = OUTPUT_DIR.parent / "dist"


def main():
    overview = OUTPUT_DIR / "剧情一览"
    collected = OUTPUT_DIR / "合集版"

    if not overview.exists() and not collected.exists():
        print(f"No output found at {OUTPUT_DIR}")
        return

    DIST_DIR.mkdir(parents=True, exist_ok=True)

    for name, path in [("剧情一览", overview), ("合集版", collected)]:
        if not path.exists():
            continue
        zip_path = DIST_DIR / f"{name}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in path.rglob("*.txt"):
                zf.write(f, f.relative_to(OUTPUT_DIR))
        size_mb = zip_path.stat().st_size / 1024 / 1024
        print(f"  {zip_path.name}: {size_mb:.1f} MB")

    print(f"Done: {DIST_DIR}")


if __name__ == "__main__":
    main()
