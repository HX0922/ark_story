#!/usr/bin/env python3
"""Extract Arknights story text from game data into readable format.

Usage:
    python extract_story.py [--data DATA_DIR] [--output OUTPUT_DIR] [--force]

数据版本与上次提取一致时跳过重建（--force 可强制）；有变化时先把上一版输出
备份到 bak/（仅保留一版），重建完成后把剧情文本差异归档到 diff/ 下的日志文件
（仅本地留档）。维护流程详见 DEVELOPMENT.md。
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
from scripts.update import (
    backup_output,
    generate_diff_log,
    load_last_version,
    read_data_version,
    save_last_version,
)


def main():
    parser = argparse.ArgumentParser(description="Extract Arknights story text")
    parser.add_argument("--data", type=Path, default=DATA_DIR)
    parser.add_argument("--output", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--force", action="store_true",
                        help="rebuild even if the data version is unchanged")
    args = parser.parse_args()

    data_dir = args.data
    output_dir = args.output
    bak_dir = output_dir.parent / "bak"
    diff_dir = output_dir.parent / "diff"

    current_version = read_data_version(data_dir)
    last_version = load_last_version()
    if not args.force and current_version is not None and current_version == last_version:
        print(f"数据版本未变（{current_version}），跳过提取；--force 可强制重建。")
        return

    has_backup = backup_output(output_dir, bak_dir)

    try:
        if output_dir.exists():
            try:
                shutil.rmtree(output_dir)
            except PermissionError:
                print("  (warning: could not fully clear output)")
        output_dir.mkdir(parents=True, exist_ok=True)

        print(f"Data: {data_dir}")
        if current_version:
            note = f"（上次：{last_version}）" if last_version else "（首次记录）"
            print(f"Data version: {current_version}{note}")
        print(f"Output: {output_dir}\n")

        print("=== 剧情故事 ===")
        extract_stories(data_dir, output_dir)

        print("\n=== 干员档案 ===")
        extract_archives(data_dir, output_dir)

        print("\n=== 合集版 ===")
        result = subprocess.run([sys.executable, str(Path(__file__).parent / "scripts" / "collect.py"),
                                 "--overview", str(output_dir / "剧情一览"),
                                 "--output", str(output_dir / "合集版")])
        if result.returncode != 0:
            raise RuntimeError(f"collect.py exited with code {result.returncode}")
    except Exception:
        if has_backup:
            print(f"\n提取失败：上一版完整输出保留在 {bak_dir}，可手动还原；版本记录未更新。")
        raise

    if has_backup:
        log_path = generate_diff_log(bak_dir, output_dir, last_version, current_version, diff_dir)
        print(f"\nDiff log: {log_path}")

    save_last_version(current_version)
    print(f"\nDone: {output_dir}")
    print("发布: python scripts/release.py （打包 overview.zip/collected.zip 并推送 GitHub Release）")


if __name__ == "__main__":
    main()
