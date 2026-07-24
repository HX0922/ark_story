"""Chapter metadata loading from game excel tables."""
from __future__ import annotations

import json
import re
import os
from collections import defaultdict
from pathlib import Path


def load_chapter_info(excel_dir: Path) -> dict[str, dict]:
    """Build {chapter_id: {index, name, category}} for all story chapters."""
    result: dict[str, dict] = {}

    # 1. Zone table (main story chapters — MAINLINE/MAIN_STORY)
    zone_tbl = json.loads((excel_dir / "zone_table.json").read_text("utf-8"))
    for zid, zdata in zone_tbl.get("zones", {}).items():
        if not isinstance(zdata, dict):
            continue
        if zdata.get("type") != "MAINLINE":
            continue
        idx = zdata.get("zoneNameTitleCurrent", "")
        second = zdata.get("zoneNameSecond", "")
        chapter_name = f"{idx}.{second}" if idx and second else second
        result[zid] = {"index": idx, "name": chapter_name, "category": "主线", "sort_key": int(idx) if idx.isdigit() else 99}

    # 1b. MAINLINE entries from story_review_table not in zone_table (chapters 15+)
    review_tbl = json.loads((excel_dir / "story_review_table.json").read_text("utf-8"))
    for rid, rdata in review_tbl.items():
        if rid in result:
            continue
        if not isinstance(rdata, dict):
            continue
        if rdata.get("entryType") == "MAINLINE":
            name = rdata.get("name", rid)
            # Extract chapter number from rid like "main_15"
            m = re.match(r"main_(\d+)", rid)
            idx = m.group(1) if m else ""
            chapter_name = f"{idx}.{name}" if idx else name
            result[rid] = {"index": idx, "name": chapter_name, "category": "主线", "sort_key": int(idx) if idx.isdigit() else 99}

    # 2. Story review table for side/mini/special

    # Collect and sort by natural order for numbering
    side_stories = []
    mini_stories = []
    special_entries = []

    for rid, rdata in review_tbl.items():
        if not isinstance(rdata, dict):
            continue
        entry_type = rdata.get("entryType", "")
        act_type = rdata.get("actType", "")
        name = rdata.get("name", "")

        if entry_type == "MAINLINE" or act_type == "MAIN_STORY":
            continue  # already covered by zone_table

        if entry_type == "ACTIVITY" and act_type == "ACTIVITY_STORY":
            side_stories.append((rid, name))
        elif entry_type == "MINI_ACTIVITY" and act_type == "MINI_STORY":
            mini_stories.append((rid, name))
        else:
            special_entries.append((rid, name, entry_type, act_type))

    # Number side stories 01..NN
    for i, (rid, name) in enumerate(side_stories, 1):
        result[rid] = {"index": f"{i:02d}", "name": f"{i:02d}.{name}", "category": "支线", "sort_key": i}

    # Number mini stories 01..NN
    for i, (rid, name) in enumerate(mini_stories, 1):
        result[rid] = {"index": f"{i:02d}", "name": f"{i:02d}.{name}", "category": "故事集", "sort_key": i}

    # Special entries — group by sub-type
    special_groups: dict[str, list] = defaultdict(list)
    for rid, name, et, at in special_entries:
        # All story_*_set_* entries are operator records
        if re.match(r"story_\w+_set", rid):
            key = "干员密录"
        elif isinstance(review_tbl.get(rid, {}).get("infoUnlockDatas"), list) and \
             len(review_tbl.get(rid, {}).get("infoUnlockDatas", [])) == 1:
            key = "干员密录"
        else:
            key = "特殊"
        special_groups[key].append((rid, name))

    for group_key, entries in special_groups.items():
        for i, (rid, name) in enumerate(entries, 1):
            result[rid] = {"index": f"{i:02d}", "name": name, "category": group_key, "sort_key": i}

    # Also handle individual records within ACTIVITY/MINI entries by checking infoUnlockDatas
    for rid, rdata in review_tbl.items():
        if rid in result:
            continue
        if not isinstance(rdata, dict):
            continue
        name = rdata.get("name", rid)
        info_list = rdata.get("infoUnlockDatas", [])
        if isinstance(info_list, list):
            for info in info_list:
                if not isinstance(info, dict):
                    continue
                txt = info.get("storyTxt", "")
                if txt:
                    # Single-scene entries are operator records
                    result[rid] = {"index": "", "name": name, "category": "干员密录", "sort_key": 998}
                    break

    return result


def load_scenes(excel_dir: Path) -> dict[str, list[dict]]:
    """Return {chapter_id: [{name, path, sort, tag}, ...]} sorted by sort."""
    review_tbl = json.loads((excel_dir / "story_review_table.json").read_text("utf-8"))
    chapters: dict[str, list[dict]] = defaultdict(list)

    for rid, rdata in review_tbl.items():
        if not isinstance(rdata, dict):
            continue
        info_list = rdata.get("infoUnlockDatas", [])
        if not isinstance(info_list, list):
            continue
        for info in info_list:
            if not isinstance(info, dict):
                continue
            txt = info.get("storyTxt", "")
            if not txt:
                continue
            chapters[rid].append({
                "name": info.get("storyName", ""),
                "path": txt,
                "sort": info.get("storySort", 0),
                "tag": info.get("avgTag", ""),
            })

    for scenes in chapters.values():
        scenes.sort(key=lambda x: x["sort"])
    return dict(chapters)
