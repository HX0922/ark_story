#!/usr/bin/env python3
"""Build 合集版 from 剧情一览 output — pure post-processing, no ordering logic needed."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# 被 extract_story.py 以子进程调用时 sys.path 不含项目根，手动补上才能 import config
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import OUTPUT_DIR


def _crlf(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\n", "\r\n")


def _collect_chapter(chapter_dir: Path, collect_path: Path) -> None:
    """Concatenate all .txt files in chapter_dir into collect_path, with chapter header."""
    txt_files = sorted(chapter_dir.glob("*.txt"))
    if not txt_files:
        return

    chapter_name = chapter_dir.name
    lines = [f"《{chapter_name}》", ""]

    for tf in txt_files:
        content = tf.read_text("utf-8", errors="replace")
        # Strip leading blank lines and trailing whitespace
        content = content.strip("\r\n")
        lines.append(content)
        lines.append("")

    text = _crlf("\r\n".join(lines))
    collect_path.parent.mkdir(parents=True, exist_ok=True)
    collect_path.write_text(text, "utf-8", newline="")


def _collect_special(overview_dir: Path, collected_dir: Path) -> None:
    """Build 合集版/特殊 from 剧情一览/特殊."""
    special_dir = overview_dir / "特殊"
    if not special_dir.exists():
        return

    out = collected_dir / "特殊"
    out.mkdir(parents=True, exist_ok=True)

    for entry in sorted(special_dir.iterdir()):
        if not entry.is_dir():
            continue

        name = entry.name  # e.g. "00.四月辑录", "06.集成战略", "01.危机合约"

        # 集成战略: per-season collected files
        if name == "06.集成战略":
            for season in sorted(entry.iterdir()):
                if not season.is_dir() or not season.name[0].isdigit():
                    # Skip non-season dirs like "挑战", "编录" etc if any remain
                    if season.is_dir():
                        # Sub-folders within seasons like 月度小队, 刻时碑林
                        # — already part of the season directory structure,
                        # handled during the season collect
                        pass
                    continue
                season_name = season.name  # "00.刻俄柏的灰蕈迷境"
                # Remove number prefix: "00.刻俄柏的灰蕈迷境" → "刻俄柏的灰蕈迷境"
                clean = season_name.split(".", 1)[1] if "." in season_name else season_name
                collect_file = out / f"06.集成战略_{clean}.txt"

                # Collect ALL .txt files recursively within the season dir
                all_files = sorted(season.rglob("*.txt"))
                lines = [f"《06.集成战略——{clean}》", ""]
                last_subdir = None
                for tf in all_files:
                    # Determine sub-directory relative to season root
                    rel = tf.relative_to(season)
                    subdir = str(rel.parent) if rel.parent != Path(".") else None
                    if subdir and subdir != last_subdir:
                        lines.append(subdir)
                        lines.append("")
                        last_subdir = subdir
                    content = tf.read_text("utf-8", errors="replace").strip("\r\n")
                    lines.append(content)
                    lines.append("")
                text = _crlf("\r\n".join(lines))
                collect_file.write_text(text, "utf-8", newline="")
        else:
            # All other categories: single collected file per category
            collect_file = out / f"{name}.txt"
            all_files = sorted(entry.rglob("*.txt"))
            if not all_files:
                continue
            lines = [f"《{name}》", ""]
            last_subdir = None
            for tf in all_files:
                rel = tf.relative_to(entry)
                subdir = str(rel.parent) if rel.parent != Path(".") else None
                if subdir and subdir != last_subdir:
                    lines.append(subdir)
                    lines.append("")
                    last_subdir = subdir
                content = tf.read_text("utf-8", errors="replace").strip("\r\n")
                lines.append(content)
                lines.append("")
            text = _crlf("\r\n".join(lines))
            collect_file.write_text(text, "utf-8", newline="")


def main():
    parser = argparse.ArgumentParser(description="Build 合集版 from 剧情一览 output")
    parser.add_argument("--overview", type=Path,
                        default=OUTPUT_DIR / "剧情一览",
                        help="Path to 剧情一览 directory")
    parser.add_argument("--output", type=Path,
                        default=OUTPUT_DIR / "合集版",
                        help="Output directory for 合集版")
    args = parser.parse_args()

    overview = Path(args.overview)
    collected = Path(args.output)

    if collected.exists():
        import shutil
        shutil.rmtree(collected)
    collected.mkdir(parents=True, exist_ok=True)

    # Regular categories: 主线, 支线, 故事集
    for cat in ["主线", "支线", "故事集"]:
        cat_dir = overview / cat
        if not cat_dir.exists():
            continue
        out_dir = collected / cat
        out_dir.mkdir(parents=True, exist_ok=True)
        for ch in sorted(cat_dir.iterdir()):
            if ch.is_dir():
                _collect_chapter(ch, out_dir / f"{ch.name}.txt")

    # 特殊
    _collect_special(overview, collected)

    # 干员 (from 干员档案)，并把对应干员的密录追加到同一文件，控制文件总数
    op_dir = overview / "干员档案"
    rec_dir = overview / "干员密录"
    rec_by_op: dict[str, list[Path]] = {}
    if rec_dir.exists():
        for tf in sorted(rec_dir.glob("*.txt")):
            rec_by_op.setdefault(tf.stem.split("_", 1)[0], []).append(tf)
    if op_dir.exists():
        out = collected / "干员"
        out.mkdir(parents=True, exist_ok=True)
        matched: set[str] = set()
        for f in sorted(op_dir.glob("*.txt")):
            parts = [f.read_text("utf-8", errors="replace").strip("\r\n")]
            op_key = f.stem.split("_", 1)[0]
            for rf in rec_by_op.get(op_key, []):
                matched.add(op_key)
                # 密录文件首行自带场景标题，直接拼接
                parts.append(rf.read_text("utf-8", errors="replace").strip("\r\n"))
            (out / f.name).write_text(_crlf("\r\n".join(parts)), "utf-8", newline="")
        orphan = [k for k in rec_by_op if k not in matched]
        if orphan:
            print(f"  (warning: 无对应干员档案的密录: {orphan})")

    total = sum(1 for _ in collected.rglob("*.txt"))
    print(f"  合集版: {total} files")


if __name__ == "__main__":
    main()
