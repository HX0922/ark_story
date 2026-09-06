#!/usr/bin/env python3
"""Package output/ into dist/ as zip archives for GitHub Release assets."""
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import OUTPUT_DIR

DIST_DIR = OUTPUT_DIR.parent / "dist"

# Release 资产名（ASCII）→ 输出子目录
ASSETS = [("overview.zip", "剧情一览"), ("collected.zip", "合集版")]


def package(output_dir: Path = OUTPUT_DIR, dist_dir: Path = DIST_DIR) -> list[Path]:
    """把剧情一览/合集版打包为 dist/ 下的 zip，返回生成的 zip 路径列表。"""
    if not output_dir.exists():
        print(f"No output found at {output_dir}")
        return []

    dist_dir.mkdir(parents=True, exist_ok=True)
    zips: list[Path] = []
    for zip_name, subdir in ASSETS:
        src = output_dir / subdir
        if not src.exists():
            print(f"  (skip: {subdir} not found)")
            continue
        zip_path = dist_dir / zip_name
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in src.rglob("*.txt"):
                zf.write(f, f.relative_to(output_dir))
        size_mb = zip_path.stat().st_size / 1024 / 1024
        print(f"  {zip_path.name}: {size_mb:.1f} MB")
        zips.append(zip_path)
    return zips


def main():
    zips = package()
    if zips:
        print(f"Done: {DIST_DIR}")


if __name__ == "__main__":
    main()
