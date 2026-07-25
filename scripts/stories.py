"""Main story extraction from story_review_table.scenes."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from scripts.parser import parse_dialog, crlf, find_story_file, safe_name
from scripts.chapters import load_chapter_info, load_scenes
from scripts.special import extract_special_obt, extract_activity_extras


def extract_stories(data_dir: Path, output_dir: Path) -> None:
    """Extract all story content."""
    story_dir = data_dir / "story"
    excel_dir = data_dir / "excel"
    if not story_dir.exists():
        print("  No story/ directory found")
        return

    chapter_info = load_chapter_info(excel_dir)
    scenes = load_scenes(excel_dir)

    # Build chapter → scenes mapping
    chapter_scenes: dict[str, list[dict]] = defaultdict(list)
    for ch_id, ch_scenes in scenes.items():
        ch = chapter_info.get(ch_id, {"index": "", "name": ch_id, "category": "干员密录"})
        for s in ch_scenes:
            s["chapter_id"] = ch_id
            s["chapter_name"] = ch["name"]
            s["category"] = ch["category"]
            chapter_scenes[ch["category"]].append(s)

    # Sort scenes by (chapter_name, sort)
    for cat in chapter_scenes:
        chapter_scenes[cat].sort(key=lambda x: (x["chapter_name"], x["sort"]))

    # Write output
    story_overview_dir = output_dir / "剧情一览"
    collected_dir = output_dir / "合集版"

    for cat_name, cat_scenes in sorted(chapter_scenes.items()):
        if not cat_scenes:
            continue

        cov_dir = story_overview_dir / cat_name
        col_dir = collected_dir / cat_name
        cov_dir.mkdir(parents=True, exist_ok=True)
        col_dir.mkdir(parents=True, exist_ok=True)

        # Group by chapter
        by_chapter: dict[str, list[dict]] = defaultdict(list)
        for s in cat_scenes:
            by_chapter[s["chapter_name"]].append(s)

        for ch_name, ch_scenes in by_chapter.items():
            # For 干员密录, write directly into category dir (no subdirectory)
            if cat_name == "干员密录":
                ch_dir = cov_dir
            else:
                ch_dir = cov_dir / ch_name
                ch_dir.mkdir(parents=True, exist_ok=True)

            # For 干员密录, extract operator name from review_id for filename
            op_name_map: dict[str, str] = {}
            if cat_name == "干员密录":
                # Load character name mapping
                char_path = excel_dir / "character_table.json"
                char_names: dict[str, str] = {}
                if char_path.exists():
                    chars_data = json.loads(char_path.read_text("utf-8"))
                    for cid, cinfo in chars_data.items():
                        if isinstance(cinfo, dict):
                            name = cinfo.get("name", "")
                            if name and "_" in cid:
                                # Build codename → display name: char_009_12fce → {12fce: 12F}
                                parts = cid.split("_")
                                codename = parts[-1] if len(parts) > 1 else cid
                                char_names[codename] = name

                for s in ch_scenes:
                    ch_id = s.get("chapter_id", "")
                    m = re.match(r"story_(\w+?)_set", ch_id)
                    if m:
                        codename = m.group(1)
                        op_name_map[ch_id] = char_names.get(codename, codename)

            collect_lines = [f"《{ch_name}》", ""]

            # Detect duplicate scene names and add (上)/(下) suffixes
            scene_names_in_chapter: list[str] = []
            scene_name_counts: dict[str, int] = {}
            for scene in ch_scenes:
                sn = scene["name"] or f"scene"
                scene_names_in_chapter.append(sn)
                scene_name_counts[sn] = scene_name_counts.get(sn, 0) + 1

            name_occurrence: dict[str, int] = {}
            dedup_names: list[str] = []
            for sn in scene_names_in_chapter:
                if scene_name_counts[sn] <= 1:
                    dedup_names.append(sn)
                else:
                    name_occurrence[sn] = name_occurrence.get(sn, 0) + 1
                    occ = name_occurrence[sn]
                    if scene_name_counts[sn] == 2:
                        suffix = "上" if occ == 1 else "下"
                    else:
                        suffix = str(occ)
                    dedup_names.append(f"{sn}({suffix})")

            for idx, scene in enumerate(ch_scenes, 1):
                safe_idx = f"{idx:02d}"
                scene_name = dedup_names[idx - 1]
                safe_title = f"{safe_idx}.{scene_name}"

                # Read story file
                txt_file = find_story_file(story_dir, scene["path"])
                if txt_file is None:
                    continue

                content = txt_file.read_text("utf-8", errors="replace")
                dialog = parse_dialog(content)
                if not dialog:
                    continue

                # Individual scene file
                scene_text = crlf(f"\r\n\r\n{safe_title}\r\n\r\n" + "\r\n".join(dialog) + "\r\n")
                if cat_name == "干员密录":
                    op_code = op_name_map.get(scene.get("chapter_id", ""), "")
                    if op_code:
                        safe_title = f"{op_code}_{scene_name}"
                    else:
                        safe_title = scene_name
                (ch_dir / f"{safe_name(safe_title)}.txt").write_text(scene_text, "utf-8", newline="")

                # Collected edition
                collect_lines.append(safe_title)
                collect_lines.append("")
                collect_lines.extend(dialog)
                collect_lines.append("")

            # Write collected edition (skip 干员密录 — handled by 合集版/干员)
            if cat_name == "干员密录":
                pass
            else:
                col_name = ch_name
                collect_text = crlf("\r\n".join(collect_lines) + "\r\n")
                (col_dir / f"{safe_name(col_name)}.txt").write_text(collect_text, "utf-8", newline="")

    # Summary
    total = sum(len(s) for s in chapter_scenes.values())
    print(f"  剧情故事: {total} scenes in {len(chapter_scenes)} categories")
    for cat, scenes in sorted(chapter_scenes.items()):
        chs = len(set(s["chapter_name"] for s in scenes))
        print(f"    {cat}: {len(scenes)} scenes in {chs} chapters")

    # Remove empty 合集版/干员密录 (no collected edition for operator records)
    dm_col = collected_dir / "干员密录"
    if dm_col.exists():
        try:
            dm_col.rmdir()
        except OSError:
            pass

    # 4. Special content from obt/ subdirectories (not in story_review_table)
    extract_special_obt(story_dir, story_overview_dir, collected_dir)

    # 5. Extra hidden scenes from activity directories (not in review_table)
    extract_activity_extras(story_dir, story_overview_dir, collected_dir, chapter_info,
                             excel_dir / "story_review_table.json")
