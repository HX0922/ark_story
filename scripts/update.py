"""Version tracking, backup and diff-log helpers for the update workflow.

工作流：游戏版本更新后重新解包 ArknightsGameResource，再运行 extract_story.py。
数据版本没变时跳过提取；有变化时把上一版 output/ 备份到 bak/（覆盖式，仅保留
一版），重建后把本次剧情文本差异归档到 diff/ 下的独立日志文件（仅本地留档）。
"""
from __future__ import annotations

import difflib
import shutil
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
STATE_FILE = PROJECT_ROOT / ".last_version"


def read_data_version(data_dir: Path) -> str | None:
    """解包资源树的版本串：优先数据目录自带 version 文件，退回 excel/data_version.txt 首行。"""
    candidates = [
        (data_dir / "version", False),
        (data_dir.parent / "version", False),
        (data_dir / "excel" / "data_version.txt", True),
    ]
    for path, first_line_only in candidates:
        try:
            text = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if not text:
            continue
        return text.splitlines()[0].strip() if first_line_only else text
    return None


def load_last_version() -> str | None:
    try:
        return STATE_FILE.read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def save_last_version(version: str | None) -> None:
    if version:
        STATE_FILE.write_text(version + "\n", encoding="utf-8")


def backup_output(output_dir: Path, bak_dir: Path) -> bool:
    """把当前输出备份到 bak_dir（覆盖式，仅保留一版）。输出无内容时返回 False。"""
    if not output_dir.exists() or not any(output_dir.iterdir()):
        return False
    if bak_dir.exists():
        shutil.rmtree(bak_dir)
    shutil.copytree(output_dir, bak_dir)
    return True


def _txt_files(base: Path) -> set[str]:
    if not base.exists():
        return set()
    return {p.relative_to(base).as_posix() for p in base.rglob("*.txt")}


def _read_lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def generate_diff_log(bak_dir: Path, output_dir: Path, old_version: str | None,
                      new_version: str | None, diff_dir: Path) -> Path:
    """对比 bak 与 output 的「剧情一览」，把差异归档为 diff/ 下的一个日志文件。"""
    old_base = bak_dir / "剧情一览"
    new_base = output_dir / "剧情一览"
    old_files = _txt_files(old_base)
    new_files = _txt_files(new_base)

    added = sorted(new_files - old_files)
    removed = sorted(old_files - new_files)
    modified = sorted(
        name for name in old_files & new_files
        if _read_lines(old_base / name) != _read_lines(new_base / name)
    )

    now = datetime.now()
    diff_dir.mkdir(parents=True, exist_ok=True)
    log_path = diff_dir / f"{now:%Y-%m-%d_%H%M}_{new_version or 'unknown'}.md"

    lines = [
        "# 剧情文本更新日志",
        "",
        f"- 生成时间：{now:%Y-%m-%d %H:%M:%S}",
        f"- 数据版本：{old_version or '（无记录）'} → {new_version or '（未知）'}",
        f"- 变更统计：新增 {len(added)} / 修改 {len(modified)} / 移除 {len(removed)}",
        "",
    ]
    if not (added or removed or modified):
        lines += ["本次更新「剧情一览」无文本变化。", ""]
    if added:
        lines += [f"## 新增（{len(added)}）", ""]
        lines += [f"- {name}" for name in added] + [""]
    if removed:
        lines += [f"## 移除（{len(removed)}）", ""]
        lines += [f"- {name}" for name in removed] + [""]
    for name in modified:
        lines += [f"## 修改：{name}", "", "```diff"]
        diff = difflib.unified_diff(
            _read_lines(old_base / name),
            _read_lines(new_base / name),
            fromfile=f"bak/{name}",
            tofile=f"output/{name}",
            lineterm="",
        )
        lines += list(diff)
        lines += ["```", ""]

    log_path.write_text("\n".join(lines), encoding="utf-8", newline="")
    return log_path
