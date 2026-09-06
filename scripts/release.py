#!/usr/bin/env python3
"""Package output/ and publish the zip archives as a GitHub Release.

Usage:
    python scripts/release.py              # 打包并推送 Release
    python scripts/release.py --dry-run    # 只打包，不推送

Release tag 使用数据版本号（.last_version，退回数据源版本文件）。同名 Release
已存在时用 --clobber 覆盖上传资产，因此对同一数据版本重复执行是安全的。
需要 gh CLI 已登录（gh auth login）。
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import DATA_DIR
from scripts.dist import package
from scripts.update import load_last_version, read_data_version


def gh_available() -> str | None:
    """返回 gh 可执行文件路径，找不到返回 None。"""
    return shutil.which("gh")


def publish(gh: str, tag: str, zips: list[Path]) -> None:
    notes = (
        f"数据版本：{tag}\n"
        f"发布时间：{datetime.now():%Y-%m-%d %H:%M:%S}\n\n"
        "- `overview.zip`：剧情一览（主线/支线/故事集/干员密录/特殊/干员档案）\n"
        "- `collected.zip`：合集版（按章节合并）\n"
    )
    view = subprocess.run([gh, "release", "view", tag], capture_output=True)
    if view.returncode == 0:
        print(f"Release {tag} 已存在，覆盖上传资产…")
        subprocess.run([gh, "release", "upload", tag, *[str(z) for z in zips], "--clobber"], check=True)
    else:
        print(f"创建 Release {tag}…")
        subprocess.run([gh, "release", "create", tag, *[str(z) for z in zips],
                        "--title", f"{datetime.now():%Y-%m-%d}",
                        "--notes", notes], check=True)


def main():
    parser = argparse.ArgumentParser(description="Package and publish a GitHub Release")
    parser.add_argument("--dry-run", action="store_true", help="只打包 zip，不推送 Release")
    args = parser.parse_args()

    version = load_last_version() or read_data_version(DATA_DIR)
    if not version:
        print("无法确定数据版本（.last_version 不存在且数据源无版本文件）")
        sys.exit(1)

    print(f"数据版本: {version}")
    zips = package()
    if not zips:
        print("没有可发布的 zip，请先运行 python extract_story.py")
        sys.exit(1)

    if args.dry_run:
        print(f"Dry run 完成，资产: {', '.join(z.name for z in zips)}（未推送）")
        return

    gh = gh_available()
    if not gh:
        print("未找到 gh CLI，请安装（winget install GitHub.cli）并 gh auth login 后重试")
        sys.exit(1)

    publish(gh, version, zips)
    remote = subprocess.run(["git", "remote", "get-url", "origin"],
                            capture_output=True, text=True).stdout.strip()
    if "github.com" in remote:
        repo = remote.split("github.com")[-1].lstrip(":/").removesuffix(".git")
        print(f"Done: https://github.com/{repo}/releases/tag/{version}")
    else:
        print("Done.")


if __name__ == "__main__":
    main()
