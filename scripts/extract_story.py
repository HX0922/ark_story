#!/usr/bin/env python3
"""Extract Arknights story text from game data into readable format.

Data sources (all under gamedata/):
    excel/story_review_table.json   — scene names, ordering, storyTxt paths
    excel/zone_table.json           — chapter names (主线/支线)
    excel/handbook_info_table.json  — operator archive text (档案资料)
    character_table.json            — operator names, recruitment contract text
    excel/battle_equip_table.json   — module flavor text (模组文本)
    story/{obt,activities}/**.txt   — dialog content

Usage:
    python scripts/extract_story.py [--data DATA_DIR] [--output OUTPUT_DIR]
"""

import argparse
import json
import os
import re
from collections import defaultdict
from pathlib import Path

# ---------------------------------------------------------------------------
# Dialog parser (story .txt DSL → clean dialog lines)
# ---------------------------------------------------------------------------


def _parse_dialog(content: str) -> list[str]:
    """Parse story .txt DSL into clean dialog lines."""
    lines: list[str] = []
    current_name: str = ""
    # Track branching state
    in_branch: bool = False
    pending_options: list[str] = []  # texts from last Decision

    for raw_line in content.split("\n"):
        line = raw_line.strip()
        if not line:
            continue

        if line.startswith("["):
            # Extract name: [name="speaker"]   text
            m = re.match(r'\[name="([^"]*)"\]\s*(.*)', line)
            if m:
                current_name = m.group(1)
                text = m.group(2).strip()
                if text:
                    name_display = current_name if current_name else ""
                    lines.append(f'"{name_display}": {text}')
                continue

            # Blocker: only show (灰幕) for meaningful full-screen black fades
            if "block=true" in line:
                m_fade = re.search(r'fadetime=([\d.]+)', line)
                if m_fade and float(m_fade.group(1)) >= 0.5:
                    lines.append("(灰幕)")
            elif line.startswith("[Dialog]"):
                lines.append("")

            # Decision: [Decision(options="text1;text2", values="1;2")]
            m_decision = re.search(r'options="([^"]*)"', line)
            if m_decision:
                options_text = m_decision.group(1)
                options = [o.strip() for o in options_text.split(";") if o.strip()]
                pending_options = options
                if len(options) > 1:
                    lines.append("选项：")
                    for i, opt in enumerate(options, 1):
                        lines.append(f"    分支{i}：{opt}")
                else:
                    # Single option: still show as a choice
                    lines.append("选项：")
                    lines.append(f"    分支1：{options[0]}")
                continue

            # Predicate: [Predicate(references="1")]
            m_pred = re.search(r'references="([^"]*)"', line)
            if m_pred:
                refs = [r.strip() for r in m_pred.group(1).split(";")]
                if len(refs) > 1 or (pending_options and len(pending_options) > 1):
                    # Multi-branch: mark the start
                    for r in refs:
                        if r in (refs[0],):  # first reference
                            pass  # handled by the options above
                    in_branch = True
                continue

            # Skip all other stage directions
            continue

        # Already-formatted dialog or branch marker
        m_branch = re.match(r"分支(\d+)：", line)
        if m_branch:
            lines.append(f"分支{m.group(1)}：")
            continue

        m = re.match(r'^"([^"]*)"\s*:\s*(.+)$', line)
        if m:
            if in_branch:
                lines.append(f"    {line}")
            else:
                lines.append(line)
            continue

        if current_name:
            if in_branch:
                lines.append(f'    "{current_name}": {line}')
            else:
                lines.append(f'"{current_name}": {line}')
        else:
            lines.append(line)

    # Collapse duplicates
    result: list[str] = []
    for l in lines:
        if l == "" and result and result[-1] == "":
            continue
        if l == "(灰幕)" and result and result[-1] == "(灰幕)":
            continue
        result.append(l)
    while result and result[-1] == "":
        result.pop()
    return result


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _crlf(text: str) -> str:
    """Ensure CRLF line endings."""
    return text.replace("\r\n", "\n").replace("\n", "\r\n")


def _find_story_file(story_dir: Path, story_txt: str) -> Path | None:
    """Find a story .txt file by its storyTxt path."""
    for prefix in ["", "obt/", "activities/"]:
        candidate = story_dir / prefix / f"{story_txt}.txt"
        if candidate.exists():
            return candidate
    return None


def _safe_name(name: str) -> str:
    """Make a filename-safe string."""
    return name.replace("/", "_").replace("\\", "_").replace(":", "_")


# ---------------------------------------------------------------------------
# Chapter metadata loading
# ---------------------------------------------------------------------------


def _load_chapter_info(excel_dir: Path) -> dict[str, dict]:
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


def _load_scenes(excel_dir: Path) -> dict[str, list[dict]]:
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


# ---------------------------------------------------------------------------
# Story extraction
# ---------------------------------------------------------------------------


def _extract_stories(data_dir: Path, output_dir: Path) -> None:
    """Extract all story content."""
    story_dir = data_dir / "story"
    excel_dir = data_dir / "excel"
    if not story_dir.exists():
        print("  No story/ directory found")
        return

    chapter_info = _load_chapter_info(excel_dir)
    scenes = _load_scenes(excel_dir)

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
                txt_file = _find_story_file(story_dir, scene["path"])
                if txt_file is None:
                    continue

                content = txt_file.read_text("utf-8", errors="replace")
                dialog = _parse_dialog(content)
                if not dialog:
                    continue

                # Individual scene file
                scene_text = _crlf(f"\r\n\r\n{safe_title}\r\n\r\n" + "\r\n".join(dialog) + "\r\n")
                if cat_name == "干员密录":
                    op_code = op_name_map.get(scene.get("chapter_id", ""), "")
                    if op_code:
                        safe_title = f"{op_code}_{scene_name}"
                    else:
                        safe_title = scene_name
                (ch_dir / f"{_safe_name(safe_title)}.txt").write_text(scene_text, "utf-8", newline="")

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
            collect_text = _crlf("\r\n".join(collect_lines) + "\r\n")
            (col_dir / f"{_safe_name(col_name)}.txt").write_text(collect_text, "utf-8", newline="")

    # Summary
    total = sum(len(s) for s in chapter_scenes.values())
    print(f"  剧情故事: {total} scenes in {len(chapter_scenes)} categories")
    for cat, scenes in sorted(chapter_scenes.items()):
        chs = len(set(s["chapter_name"] for s in scenes))
        print(f"    {cat}: {len(scenes)} scenes in {chs} chapters")

    # 4. Special content from obt/ subdirectories (not in story_review_table)
    _extract_special_obt(story_dir, story_overview_dir, collected_dir)

    # 5. Extra hidden scenes from activity directories (not in review_table)
    _extract_activity_extras(story_dir, story_overview_dir, collected_dir, chapter_info,
                             excel_dir / "story_review_table.json")


def _extract_activity_extras(story_dir: Path, overview_dir: Path, collected_dir: Path,
                              chapter_info: dict, review_path: Path) -> None:
    """Scan activity dirs for hidden/st files not in review_table, add as SP scenes."""
    # Special activity directories → (category, subdir_path)
    _SPECIAL_ACT_DIRS = {
        "act1lock": ("特殊", "02.荷谟伊智境"),
        "act3fun": ("特殊", "00.四月辑录/03.狂弹要塞！罗德大兵集结"),
        "act4fun": ("特殊", "00.四月辑录/04.主播U：全能系美少女"),
        "act5fun": ("特殊", "00.四月辑录/05.好得不能再好了！泰拉投资大师课"),
        "act5d1": ("特殊", "01.危机合约"),
        "act7fun": ("特殊", "00.四月辑录/07.Rhodes Island Epic 黑色博士坠落"),
        "act8d2": ("特殊", "00.四月辑录/01.断罪者的挑战状"),
        "act12d6": ("特殊", "05.集成战略/01.刻俄柏的灰蕈迷境"),
        "act17d1": ("特殊", "活动/01.多维合作"),
        "act17d7": ("特殊", "00.四月辑录/02.泰拉 说唱之夜！"),
        "act1vautochess": ("特殊", "活动/03.卫戍协议"),
    }

    # Skip these activity directories entirely
    _SKIP_ACT_DIRS = {
        "bossrush", "guide", "ref", "training", "traininglevel",
        "battleavg", "uiavg", "mark",
        "act1sandbox", "act6fun",
    }

    # Scene name mapping for special activities: act_dir -> {filename_stem: scene_name}
    _SPECIAL_SCENE_NAMES = {
        "act1lock": {
            "level_act1lock_entry": "01.固定开头AVG",
            "level_act1lock_st01": "02.开头AVG",
            "level_act1lock_st02": "03.结尾AVG",
        },
        "act3fun": {
            "level_act3fun_entry": "01.狂弹要塞",
            "level_act3fun_03_end": "02.BF-3 没想到还有一关",
        },
        "act4fun": {
            "level_act4fun_entry": "01.新星主播",
            "level_act4fun_01_end": "02.再也没有什么能阻止她了",
            "level_act4fun_02_end": "03.警惕新型金融诈骗",
            "level_act4fun_03_end": "04.她不禁开始思索是谁动了自己的瘤奶",
            "level_act4fun_04_end": "05.一生四，四生三，三生万物",
            "level_act4fun_05_end": "06.断罪者最喜欢的一集",
            "level_act4fun_06_end": "07.敬请收看：爱、主播&单推人",
            "level_act4fun_07_end": "08.就那样吧",
        },
        "act5fun": {
            "level_act5fun_entry": "01.金牌讲师",
            "level_act5fun_01_end": "02.IM-1 水中捞月",
        },
        "act7fun": {
            "level_act7fun_entry": "01.摧毁他们，不择手段",
            "level_act7fun_01_end": "02.RE-1 活动手指",
            "level_act7fun_02_end": "03.RE-2 正式开打",
            "level_act7fun_03_end": "04.RE-3 狂轰乱炸",
            "level_act7fun_04_end": "05.RE-4 兵力压制",
            "level_act7fun_05_end": "06.RE-5 渐入佳境",
            "level_act7fun_06_end": "07.RE-6 最终考核",
        },
        "act8d2": {
            "level_act8d2_entry": "01.艺术之神",
        },
        "act12d6": {
            "level_act12d6_entry": "01.序章",
            "level_act12d6_ending_1": "02.迷尘幻梦",
            "level_act12d6_ending_2": "03.茫然行者",
            "level_act12d6_ending_3": "04.归于荒野",
        },
        "act17d1": {
            "level_act17d1_entry": "01.多维合作",
        },
        "act17d7": {
            "level_act17d7_entry": "01.嘻哈之王",
            "level_act17d7_01_end": "02.LTTB Extraordinary rap battle!",
        },
        "act1vautochess": {
            "level_act1vautochess_entry": "01.卫戍协议",
        },
    }

    review_tbl = json.loads(review_path.read_text("utf-8"))
    
    # Build known storyTxt set
    known = set()
    for rid, rdata in review_tbl.items():
        if not isinstance(rdata, dict): continue
        for info in (rdata.get('infoUnlockDatas') or []):
            if isinstance(info, dict) and info.get('storyTxt'):
                known.add(info['storyTxt'])
    
    # Map activity dir → review_id
    act_to_rid = {}
    for rid, rdata in review_tbl.items():
        if not isinstance(rdata, dict): continue
        for info in (rdata.get('infoUnlockDatas') or []):
            if not isinstance(info, dict): continue
            txt = info.get('storyTxt', '')
            m = re.match(r'activities/([^/]+)/', txt)
            if m:
                act_to_rid[m.group(1)] = rid
    
    act_dir = story_dir / "activities"
    if not act_dir.exists(): return
    
    total_extra = 0
    for act in sorted(os.listdir(act_dir)):
        act_path = act_dir / act
        if not act_path.is_dir(): continue

        # Skip blacklisted directories
        if act in _SKIP_ACT_DIRS:
            continue

        # Determine correct category for this activity
        if act in _SPECIAL_ACT_DIRS:
            sp_cat, sp_subdir = _SPECIAL_ACT_DIRS[act]
        else:
            sp_cat, sp_subdir = None, None
        
        # Find hidden/extras
        extras = []
        for f in sorted(act_path.iterdir()):
            if not f.suffix == '.txt': continue
            story_txt = f"activities/{act}/{f.stem}"
            if story_txt in known: continue
            
            content = f.read_text('utf-8', errors='replace')
            # Try HEADER tag first
            m = re.search(r'\]\s*([^\[]+?)$', content.split('\n')[0].strip())
            if m and m.group(1).strip():
                title = m.group(1).strip()
            else:
                m2 = re.search(r'HEADER[^)]*\)\]\s*(.+)', content)
                title = m2.group(1).strip() if m2 else f.stem
            # If regex2 captured a line starting with [ (e.g. stage directions), fallback to stem
            if title.startswith("["):
                title = f.stem
            
            if title and not title.startswith('['):
                # Truncate long titles to avoid filesystem limits
                if len(title) > 60:
                    title = title[:57] + "..."
                extras.append((f, title))
        
        if not extras: continue
        
        # Find which chapter this belongs to
        if sp_cat is not None:
            ch_cat = sp_cat
            ch_name = sp_subdir
        else:
            rid = act_to_rid.get(act, act)
            ch = chapter_info.get(rid, {"name": act, "category": "支线"})
            ch_name = ch.get("name", act)
            ch_cat = ch.get("category", "支线")
        
        # Find max scene number in existing chapter
        cov_dir = overview_dir / ch_cat / ch_name
        existing = sorted(cov_dir.glob("*.txt")) if cov_dir.exists() else []
        max_num = len(existing)  # scenes are numbered 01-NN
        
        col_dir = collected_dir / ch_cat
        col_dir.mkdir(parents=True, exist_ok=True)
        
        # Pre-classify extras as mapped/unmapped for correct numbering
        extras_classified = []
        for fpath, title in extras:
            is_mapped = (sp_cat is not None and act in _SPECIAL_SCENE_NAMES
                         and fpath.stem in _SPECIAL_SCENE_NAMES[act])
            extras_classified.append((fpath, title, is_mapped))

        # Count mapped files to offset unmapped numbering
        mapped_count = sum(1 for _, _, m in extras_classified if m)
        next_unmapped = max_num + mapped_count + 1  # after existing + mapped

        for fpath, title, is_mapped in extras_classified:
            # Strip common prefixes like "隐藏AVG1 " from titles
            clean_title = re.sub(r'^隐藏AVG\d+\s*', '', title)
            if is_mapped:
                clean_title = _SPECIAL_SCENE_NAMES[act][fpath.stem]

            if sp_cat is not None:
                if is_mapped:
                    safe_title = clean_title  # already includes NN. prefix from mapping
                else:
                    safe_title = f"{next_unmapped:02d}.{clean_title}"
                    next_unmapped += 1
            else:
                safe_title = f"{next_unmapped:02d}.SP_{clean_title}"
                next_unmapped += 1

            dialog = _parse_dialog(fpath.read_text('utf-8', errors='replace'))
            if not dialog: continue

            scene_text = _crlf(f"\r\n\r\n{safe_title}\r\n\r\n" + "\r\n".join(dialog) + "\r\n")
            cov_dir.mkdir(parents=True, exist_ok=True)
            (cov_dir / f"{_safe_name(safe_title)}.txt").write_text(scene_text, 'utf-8', newline='')

            # Append to collected edition
            collect_path = col_dir / f"{_safe_name(ch_name)}.txt"
            if collect_path.exists():
                existing_text = collect_path.read_text('utf-8', errors='replace')
                append_text = f"\r\n{safe_title}\r\n\r\n" + "\r\n".join(dialog) + "\r\n"
                collect_path.write_text(existing_text.rstrip('\r\n') + append_text, 'utf-8', newline='')

            total_extra += 1
    
    if total_extra > 0:
        print(f"    活动额外场景: {total_extra} scenes")


# ---------------------------------------------------------------------------
# Special OBT content (not in story_review_table)
# ---------------------------------------------------------------------------


def _extract_special_obt(story_dir: Path, overview_dir: Path, collected_dir: Path) -> None:
    """Extract special content from obt/ subdirectories."""
    obt = story_dir / "obt"
    if not obt.exists():
        return

    # Mapping: obt subdir → (display name, numbering prefix)
    special_dirs = {
        "rogue": ("集成战略", "05"),
        "roguelike": ("集成战略", "05"),
        "rune": ("危机合约", "01"),
        "sandboxperm": ("生息演算", "06"),
        "record": ("主线", ""),
    }

    # Content-based name mapping (built from sample comparison)
    _SPECIAL_NAME_MAP = {
        "01.level_rogue1_ending_1": "05.集成战略/02.傀影与猩红孤钻/02.舞会终场",
        "01.ui_rune_overall_cc": "01.危机合约/01.危机合约",
        "02.ui_rune_overall_cc": "01.危机合约/02.荒芜行动 P1",
        "02.level_rogue1_ending_2": "05.集成战略/02.傀影与猩红孤钻/03.滑稽喜剧",
        "03.level_rogue1_ending_3": "05.集成战略/02.傀影与猩红孤钻/04.盛大揭幕",
        "04.level_rogue1_ending_4": "05.集成战略/02.傀影与猩红孤钻/05.沉默之章",
        "05.level_rogue1_entry": "05.集成战略/02.傀影与猩红孤钻/01.序章",
        "12.level_rogue2_ending_1": "05.集成战略/03.水月与深蓝之树/02.平凡即是喜乐",
        "13.level_rogue2_ending_2": "05.集成战略/03.水月与深蓝之树/03.静谧时代",
        "14.level_rogue2_ending_3": "05.集成战略/03.水月与深蓝之树/04.息潮的代价",
        "15.level_rogue2_ending_4": "05.集成战略/03.水月与深蓝之树/05.如星空般深蓝",
        "16.level_rogue2_entry": "05.集成战略/03.水月与深蓝之树/01.序章",
        "17.level_rogue3_ending_1": "05.集成战略/04.探索者的银凇止境/02.越过群山",
        "18.level_rogue3_ending_2": "05.集成战略/04.探索者的银凇止境/03.直至冬夜降临",
        "19.level_rogue3_ending_3": "05.集成战略/04.探索者的银凇止境/04.自深处的一瞥",
        "20.level_rogue3_ending_4": "05.集成战略/04.探索者的银凇止境/05.终始",
        "21.level_rogue3_entry": "05.集成战略/04.探索者的银凇止境/01.序章",
        "22.level_rogue4_ending_2": "05.集成战略/05.萨卡兹的无终奇语/03.双王记",
        "23.level_rogue4_ending_1": "05.集成战略/05.萨卡兹的无终奇语/02.憧憬未来",
        "24.level_rogue4_ending_3": "05.集成战略/05.萨卡兹的无终奇语/04.天使之城",
        "26.level_rogue4_ending_4": "05.集成战略/05.萨卡兹的无终奇语/05.遁入阇那",
        "27.level_rogue4_ending_5": "05.集成战略/05.萨卡兹的无终奇语/06.无瑕之日",
        "28.level_rogue4_entry": "05.集成战略/05.萨卡兹的无终奇语/01.序章",
        "33.level_rogue5_ending_1": "05.集成战略/06.岁的界园志异/02.依律镇抚",
        "34.level_rogue5_ending_2": "05.集成战略/06.岁的界园志异/03.长卷留痕",
        "35.level_rogue5_ending_3": "05.集成战略/06.岁的界园志异/04.黑白入玄",
        "36.level_rogue5_ending_4": "05.集成战略/06.岁的界园志异/05.无中生有",
        "37.level_rogue5_ending_5": "05.集成战略/06.岁的界园志异/06.落子无悔",
        "38.level_rogue5_entry": "05.集成战略/06.岁的界园志异/01.序章",
        "69.sandbox_1_ending_1": "06.生息演算/01.沙中之火/02.结局1",
        "70.sandbox_1_ending_2": "06.生息演算/01.沙中之火/03.结局2",
        "71.sandbox_1_ending_3": "06.生息演算/01.沙中之火/04.结局3",
        "72.sandbox_1_entry": "06.生息演算/01.沙中之火/01.沙中之火",
        "73.sandbox_2_entry": "06.生息演算/02.沙洲遗闻/01.初来乍到",
        "74.sandbox_2_ending_1": "06.生息演算/02.沙洲遗闻/02.见证往昔",
        "75.sandbox_2_ending_2": "06.生息演算/02.沙洲遗闻/03.寻宝与援兵",
        "76.sandbox_2_ending_3": "06.生息演算/02.沙洲遗闻/04.阿尔萨兰的秘密",
        "77.sandbox_2_ending_4": "06.生息演算/02.沙洲遗闻/05.和平的回归",
    }

    special_count = 0

    for subdir, (display_name, prefix) in special_dirs.items():
        src = obt / subdir
        if not src.exists():
            continue
        txt_files = sorted(src.rglob("*.txt"))
        if not txt_files:
            continue

        # Each special type gets its own subdirectory
        if prefix:
            dir_name = f"{prefix}.{display_name}"
        else:
            dir_name = display_name

        cov_dir = overview_dir / "特殊" / dir_name
        col_dir = collected_dir / "特殊"
        cov_dir.mkdir(parents=True, exist_ok=True)
        col_dir.mkdir(parents=True, exist_ok=True)

        collect_lines: list[str] = []
        for idx, fpath in enumerate(txt_files, 1):
            rel = fpath.relative_to(src)
            scene_name = rel.stem
            safe_title = f"{idx:02d}.{scene_name}"

            # Check if this file has a known sample name
            mapped = _SPECIAL_NAME_MAP.get(safe_title)
            # Also check if any alternative prefix maps to this scene_name
            if not mapped:
                for alt_prefix in range(1, 100):
                    alt_key = f"{alt_prefix:02d}.{scene_name}"
                    alt_mapped = _SPECIAL_NAME_MAP.get(alt_key)
                    if alt_mapped:
                        mapped = alt_mapped
                        break

            if mapped:
                mapped_parts = mapped.split("/")
                safe_title = mapped_parts[-1]
                mapped_dir = os.path.dirname(mapped)
                if mapped_dir:
                    file_cov_dir = overview_dir / "特殊" / mapped_dir
                else:
                    file_cov_dir = cov_dir
            else:
                # Unmapped files go into a subdirectory by source type
                # Classify by filename pattern
                if "month" in scene_name.lower() or "record" in scene_name.lower():
                    file_cov_dir = cov_dir / "月度记录"
                elif "challenge" in scene_name.lower():
                    file_cov_dir = cov_dir / "挑战"
                elif "endbook" in scene_name.lower():
                    file_cov_dir = cov_dir / "编录"
                elif "dialog" in scene_name.lower() or "tutorial" in scene_name.lower():
                    file_cov_dir = cov_dir / "其他对话"
                else:
                    file_cov_dir = cov_dir / "其他"
            file_cov_dir.mkdir(parents=True, exist_ok=True)
            content = fpath.read_text("utf-8", errors="replace")
            dialog = _parse_dialog(content)
            if not dialog:
                continue
            scene_text = _crlf(f"\r\n\r\n{safe_title}\r\n\r\n" + "\r\n".join(dialog) + "\r\n")
            (file_cov_dir / f"{_safe_name(safe_title)}.txt").write_text(scene_text, "utf-8", newline="")

            # Handle duplicate mappings: same source → multiple output names
            base_stem = scene_name
            for alt_prefix in range(1, 100):
                alt_key = f"{alt_prefix:02d}.{base_stem}"
                if alt_key == safe_title:
                    continue
                alt_mapped = _SPECIAL_NAME_MAP.get(alt_key)
                if alt_mapped:
                    alt_parts = alt_mapped.split("/")
                    alt_title = alt_parts[-1]
                    alt_dir = os.path.dirname(alt_mapped)
                    if alt_dir:
                        alt_cov_dir = overview_dir / "特殊" / alt_dir
                    else:
                        alt_cov_dir = cov_dir
                    alt_cov_dir.mkdir(parents=True, exist_ok=True)
                    alt_text = _crlf(f"\r\n\r\n{alt_title}\r\n\r\n" + "\r\n".join(dialog) + "\r\n")
                    (alt_cov_dir / f"{_safe_name(alt_title)}.txt").write_text(alt_text, "utf-8", newline="")
                    special_count += 1
                    collect_lines.append(alt_title)
                    collect_lines.append("")
                    collect_lines.extend(dialog)
                    collect_lines.append("")
            collect_lines.append(safe_title)
            collect_lines.append("")
            collect_lines.extend(dialog)
            collect_lines.append("")
            special_count += 1

        if collect_lines:
            col_name = dir_name
            collect_text = _crlf("\r\n".join(collect_lines) + "\r\n")
            (col_dir / f"{_safe_name(col_name)}.txt").write_text(collect_text, "utf-8", newline="")

    if special_count > 0:
        print(f"    特殊(obt): {special_count} scenes")


# ---------------------------------------------------------------------------
# Operator archive extraction
# ---------------------------------------------------------------------------


def _extract_archives(data_dir: Path, output_dir: Path) -> None:
    """Extract operator archive data."""
    excel_dir = data_dir / "excel"
    handbook_path = excel_dir / "handbook_info_table.json"
    equip_path = excel_dir / "battle_equip_table.json"
    review_path = excel_dir / "story_review_table.json"
    story_dir = data_dir / "story"

    if not handbook_path.exists():
        print("  handbook_info_table.json not found, skipping archives")
        return

    # Load data
    hb_data = json.loads(handbook_path.read_text("utf-8"))["handbookDict"]
    char_path = excel_dir / "character_table.json"
    chars = json.loads(char_path.read_text("utf-8")) if char_path.exists() else {}
    equip_tbl = json.loads(equip_path.read_text("utf-8")) if equip_path.exists() else {}
    review_tbl = json.loads(review_path.read_text("utf-8")) if review_path.exists() else {}

    # Load module story text from uniequip_table.json
    uni_path = excel_dir / "uniequip_table.json"
    uni_tbl = json.loads(uni_path.read_text("utf-8")) if uni_path.exists() else {}
    equip_dict = uni_tbl.get("equipDict", {})
    char_equip = uni_tbl.get("charEquip", {})

    # Load voice lines from charword_table.json
    charword_path = excel_dir / "charword_table.json"
    voice_data: dict[str, list[dict]] = defaultdict(list)
    # Alter voice split mapping: base char_id → [(alter_char_id, variant_index)]
    _ALTER_VOICE_SPLIT: dict[str, list[tuple[str, int]]] = {
        "char_002_amiya": [("char_002_amiya", 0), ("char_1001_amiya2", 1), ("char_1037_amiya3", 2)],
    }
    if charword_path.exists():
        cw = json.loads(charword_path.read_text("utf-8"))
        for wid, wdata in (cw.get("charWords") or {}).items():
            if not isinstance(wdata, dict):
                continue
            cid = wdata.get("charId", "")
            voice_id = wdata.get("voiceId", "")
            if not cid or not voice_id.startswith("CN"):
                continue
            voice_data[cid].append({
                "title": wdata.get("voiceTitle", ""),
                "text": wdata.get("voiceText", ""),
                "index": wdata.get("voiceIndex", 0),
                "unlock": wdata.get("lockDescription", ""),
            })
        # Sort voice lines by index
        for cid in voice_data:
            voice_data[cid].sort(key=lambda x: x["index"])
        
        # Split alter voice lines for operators with multiple forms
        for base_id, splits in _ALTER_VOICE_SPLIT.items():
            if base_id not in voice_data:
                continue
            all_voices = voice_data[base_id]
            # Group by title and detect variant count
            by_title: dict[str, list] = defaultdict(list)
            for v in all_voices:
                by_title[v["title"]].append(v)
            
            # Create split voice lists for each alter
            split_lists: dict[str, list] = defaultdict(list)
            for title, variants in by_title.items():
                for alter_id, var_idx in splits:
                    if var_idx < len(variants):
                        split_lists[alter_id].append(variants[var_idx])
                    elif len(variants) == 1:
                        # Single-variant title → shared across all alters
                        split_lists[alter_id].append(variants[0])
            
            # Replace original and populate alter lists
            for alter_id, voices in split_lists.items():
                voices.sort(key=lambda x: (splits[0][1] if alter_id == base_id else 0, x["index"]))
                if alter_id == base_id:
                    voice_data[base_id] = voices
                else:
                    voice_data[alter_id] = voices

    # Build module text index
    module_text: dict[str, list[dict]] = defaultdict(list)
    for eid, edata in equip_tbl.items():
        if not isinstance(edata, dict):
            continue
        for phase in edata.get("phases", []):
            for part in phase.get("parts", []):
                tdb = part.get("overrideTraitDataBundle", {})
                aot = part.get("addOrOverrideTalentDataBundle", {})
                for bundle in (tdb, aot):
                    if not isinstance(bundle, dict):
                        continue
                    for c in (bundle.get("candidates") or []):
                        if not isinstance(c, dict):
                            continue
                        desc = c.get("additionalDescription", "") or c.get("description", "") or ""
                        if not desc:
                            continue
                        m = re.match(r"uniequip_\d+_(.+)", eid)
                        if m:
                            char_hint = m.group(1)
                            module_text[char_hint].append({
                                "equip_id": eid, "level": phase.get("equipLevel", 0), "text": desc,
                            })

    # Build operator record index
    op_records: dict[str, list[dict]] = defaultdict(list)
    for rid, rdata in review_tbl.items():
        if not isinstance(rdata, dict) or rdata.get("entryType") != "RECORD":
            continue
        for info in (rdata.get("infoUnlockDatas") or []):
            if not isinstance(info, dict):
                continue
            txt = info.get("storyTxt", "")
            if not txt:
                continue
            op_records[rid].append({"name": info.get("storyName", ""), "path": txt})

    # Match records to operators
    record_by_char: dict[str, list[dict]] = defaultdict(list)
    for rid, records in op_records.items():
        rdata = review_tbl.get(rid, {})
        rname = rdata.get("name", "")
        for cid, cinfo in chars.items():
            if not isinstance(cinfo, dict):
                continue
            if cinfo.get("name", "") and cinfo["name"] in rname:
                record_by_char[cid].extend(records)
                break

    # Known alter professions (not in character_table for older data versions)
    _ALTER_PROFESSIONS: dict[str, str] = {
        "char_1001_amiya2": "近卫",
        "char_1037_amiya3": "医疗",
    }

    # Profession display names
    prof_cn = {"CASTER": "术师", "WARRIOR": "近卫", "MEDIC": "医疗",
               "SNIPER": "狙击", "TANK": "重装", "SUPPORT": "辅助",
               "SPECIAL": "特种", "PIONEER": "先锋"}

    archive_dir = output_dir / "剧情一览" / "干员档案"
    archive_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    written_names: dict[str, int] = {}

    for char_id, hb_entry in sorted(hb_data.items()):
        if not isinstance(hb_entry, dict):
            continue
        op_info = chars.get(char_id, {})
        if not isinstance(op_info, dict):
            continue
        op_name = op_info.get("name", char_id)
        if not op_name:
            continue

        story_items = hb_entry.get("storyTextAudio", [])

        # Collect all patch targets (alters referenced in PATCH sections within stories)
        patch_targets: set[str] = set()
        for item in story_items:
            if not isinstance(item, dict):
                continue
            for story in (item.get("stories") or []):
                if not isinstance(story, dict):
                    continue
                for pid in (story.get("patchIdList") or []):
                    if pid != char_id and pid.startswith("char_"):
                        patch_targets.add(pid)

        # Write base form
        _write_one_archive(char_id, op_name, story_items, None, chars, archive_dir,
                           written_names, prof_cn, module_text, record_by_char, story_dir,
                           _ALTER_PROFESSIONS, equip_dict, char_equip, voice_data)
        count += 1

        # Write alter forms
        for patch_id in sorted(patch_targets):
            pinfo = chars.get(patch_id, {})
            pname = pinfo.get("name", op_name) if isinstance(pinfo, dict) else op_name
            _write_one_archive(patch_id, pname, story_items, patch_id, chars, archive_dir,
                               written_names, prof_cn, module_text, record_by_char, story_dir,
                               _ALTER_PROFESSIONS, equip_dict, char_equip, voice_data)
            count += 1

    print(f"  干员档案: {count} operators")

    # Build 合集版/干员: operator archive + appended operator records
    _build_collected_operators(output_dir)


def _build_collected_operators(output_dir: Path) -> None:
    """Combine operator archives with their records into 合集版/干员."""
    archive_dir = output_dir / "剧情一览" / "干员档案"
    records_dir = output_dir / "剧情一览" / "干员密录"
    collect_dir = output_dir / "合集版" / "干员"
    
    if not archive_dir.exists():
        return
    
    collect_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    
    for af in sorted(archive_dir.iterdir()):
        if not af.suffix == '.txt':
            continue
        
        # Read archive content
        archive_text = af.read_text("utf-8", errors="replace")
        
        # Find matching operator record: extract char_id from filename
        # Filename: 阿米娅_char_002_amiya.txt → codename = ami(ya)
        stem = af.stem
        parts = stem.rsplit('_', 1)
        char_hint = parts[-1] if len(parts) > 1 else stem
        
        # Try to find matching record file in 干员密录
        record_text = ""
        if records_dir.exists():
            # Try fuzzy match: operator name in record filename
            op_name = stem.rsplit('_', 1)[0] if '_' in stem else stem
            for rf in sorted(records_dir.iterdir()):
                if rf.suffix != '.txt':
                    continue
                rname = rf.stem.split('_')[0] if '_' in rf.stem else rf.stem
                if op_name == rname or op_name in rname or rname in op_name:
                    record_text = rf.read_text("utf-8", errors="replace")
                    break
        
        # Combine
        output = archive_text.rstrip()
        if record_text:
            # Remove the operator name prefix from record (first line)
            rec_lines = record_text.split('\n')
            # Find where the actual story starts (skip the operator name header)
            output += "\r\n\r\n" + "\r\n".join(rec_lines)
        
        (collect_dir / af.name).write_text(output, "utf-8", newline="")
        count += 1
    
    if count > 0:
        print(f"    合集版/干员: {count} operators")


def _write_one_archive(
    char_id: str, op_name: str, story_items: list, patch_filter: str | None,
    chars: dict, archive_dir: Path, written_names: dict, prof_cn: dict,
    module_text: dict, record_by_char: dict, story_dir: Path,
    alter_profs: dict | None = None,
    equip_dict: dict | None = None,
    char_equip: dict | None = None,
    voice_data: dict | None = None,
) -> None:
    """Write one operator archive file. If patch_filter is set, only include PATCH sections for that alter."""
    op_info = chars.get(char_id, {})
    prof = op_info.get("profession", "") if isinstance(op_info, dict) else ""
    # Fall back to known alter profession map
    if not prof and alter_profs:
        prof = alter_profs.get(char_id, "")

    # Determine filename
    base_key = op_name
    count_key = op_name
    if patch_filter:
        # Alter: append profession in parentheses
        cn_prof = prof_cn.get(prof, prof)
        display_name = f"{op_name}({cn_prof})"
        file_key = f"{op_name}_{char_id}"
    else:
        display_name = op_name
        file_key = f"{op_name}_{char_id}"

    # Build content
    lines: list[str] = [display_name, ""]
    lines.append("1.人员档案")
    lines.append("")

    for item in story_items:
        if not isinstance(item, dict):
            continue
        title = item.get("storyTitle", "")
        unlock = item.get("unLockString", "") or "初始开放"

        # Filter by patch: check if ANY story in this section targets the alter
        section_matches = True  # default: include for base form
        if patch_filter:
            section_matches = False
            for story in (item.get("stories") or []):
                if not isinstance(story, dict):
                    continue
                if patch_filter in (story.get("patchIdList") or []):
                    section_matches = True
                    break
            if not section_matches:
                continue

        stories = item.get("stories", [])
        if title:
            lines.append(title)
            lines.append("")
            lines.append(unlock)
            lines.append("")
        for story in stories:
            if not isinstance(story, dict):
                continue
            text = story.get("storyText", "")
            if text:
                lines.append(text)
                lines.append("")

    # 2. Related items
    lines.append("2.相关道具")
    lines.append("")
    usage = op_info.get("itemUsage", "") if isinstance(op_info, dict) else ""
    desc = op_info.get("itemDesc", "") if isinstance(op_info, dict) else ""
    if usage:
        lines.append("招聘合同")
        lines.append("")
        if desc:
            lines.append(desc)
            lines.append("")
        lines.append(usage)
        lines.append("")

    # 3. Module text — story/flavor text from uniequip_table.equipDict
    module_ids = (char_equip or {}).get(char_id, [])
    if module_ids:
        lines.append("3.模组")
        lines.append("")
        for mod_id in module_ids:
            mod_info = (equip_dict or {}).get(mod_id, {})
            if not isinstance(mod_info, dict):
                continue
            mod_name = mod_info.get("uniEquipName", "")
            mod_desc = mod_info.get("uniEquipDesc", "")
            if mod_name:
                lines.append(mod_name)
                lines.append("")
            if mod_desc:
                lines.append(mod_desc)
                lines.append("")

    # 4. Operator records
    records = record_by_char.get(char_id, [])
    if records:
        lines.append("4.干员密录")
        lines.append("")
        for rec in records:
            lines.append(f"【{rec['name']}】")
            lines.append("")
            txt_file = _find_story_file(story_dir, rec["path"])
            if txt_file:
                content = txt_file.read_text("utf-8", errors="replace")
                dialog = _parse_dialog(content)
                lines.extend(dialog)
                lines.append("")

    # 5. Voice lines
    voices = (voice_data or {}).get(char_id, [])
    if voices:
        lines.append("5.干员语音")
        lines.append("")
        current_title = ""
        for v in voices:
            title = v["title"]
            text = v["text"]
            unlock = v.get("unlock", "")
            if title != current_title:
                lines.append(title)
                lines.append("")
                current_title = title
            if unlock:
                lines.append(f"（{unlock}）")
            lines.append(text)
            lines.append("")

    # Subdirectory by pinyin
    first_char = display_name[0]
    # (subdir classification no longer used — all files flat)

    file_name = f"{_safe_name(display_name)}_{char_id}.txt"
    text = _crlf("\r\n".join(lines) + "\r\n")
    (archive_dir / file_name).write_text(text, "utf-8", newline="")

def main():
    parser = argparse.ArgumentParser(description="Extract Arknights story text")
    parser.add_argument(
        "--data",
        default="/mnt/d/Documents/projects/ark-unpack/ArknightsGameData_zh/zh_CN/gamedata",
    )
    parser.add_argument(
        "--output",
        default="/mnt/d/Documents/projects/ark_story/output",
    )
    args = parser.parse_args()

    data_dir = Path(args.data)
    output_dir = Path(args.output)

    # Clear previous output (may fail on drvfs due to Windows file locks)
    import shutil
    if output_dir.exists():
        try:
            shutil.rmtree(output_dir)
        except PermissionError:
            print("  (warning: could not fully clear output — stale files may remain)")
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"Data: {data_dir}")
    print(f"Output: {output_dir}\n")

    print("=== 剧情故事 ===")
    _extract_stories(data_dir, output_dir)

    print("\n=== 干员档案 ===")
    _extract_archives(data_dir, output_dir)

    print(f"\nDone: {output_dir}")


if __name__ == "__main__":
    main()


# Minimal pinyin initial lookup. Built from sample + common chars.
_PINYIN_INITIALS: dict[str, str] = {
    "阿": "A","艾": "A","安": "A","奥": "A",
    "白": "B","柏": "B","拜": "B","斑": "B","板": "B","暴": "B","贝": "B","本": "B","比": "B","碧": "B","鞭": "B","冰": "B","波": "B","博": "B","不": "B","布": "B",
    "财": "C","苍": "C","曹": "C","草": "C","查": "C","柴": "C","缠": "C","昌": "C","陈": "C","承": "C","程": "C","赤": "C","初": "C","楚": "C","春": "C","茨": "C","刺": "C","翠": "C",
    "达": "D","大": "D","代": "D","但": "D","淡": "D","刀": "D","德": "D","灯": "D","迪": "D","地": "D","蒂": "D","典": "D","电": "D","丁": "D","东": "D","都": "D","杜": "D","渡": "D","断": "D","多": "D",
    "厄": "E","恩": "E",
    "法": "F","凡": "F","芳": "F","菲": "F","费": "F","芬": "F","丰": "F","风": "F","芙": "F","弗": "F","伏": "F","福": "F","抚": "F",
    "盖": "G","干": "G","高": "G","歌": "G","格": "G","根": "G","工": "G","古": "G","谷": "G","顾": "G","关": "G","光": "G","归": "G","桂": "G","郭": "G",
    "哈": "H","海": "H","寒": "H","汉": "H","赫": "H","鹤": "H","黑": "H","恒": "H","红": "H","厚": "H","胡": "H","虎": "H","花": "H","华": "H","槐": "H","环": "H","荒": "H","黄": "H","灰": "H","火": "H",
    "嵇": "J","基": "J","吉": "J","棘": "J","纪": "J","嘉": "J","贾": "J","简": "J","建": "J","江": "J","杰": "J","洁": "J","金": "J","锦": "J","近": "J","荆": "J","晶": "J","九": "J","狙": "J","巨": "J",
    "卡": "K","凯": "K","康": "K","珂": "K","可": "K","克": "K","刻": "K","空": "K","库": "K","宽": "K","奎": "K","昆": "K",
    "拉": "L","莱": "L","蓝": "L","朗": "L","雷": "L","冷": "L","黎": "L","李": "L","里": "L","丽": "L","莲": "L","良": "L","林": "L","灵": "L","铃": "L","令": "L","刘": "L","流": "L","柳": "L","龙": "L","卢": "L","鲁": "L","露": "L","吕": "L","绿": "L","罗": "L","洛": "L",
    "玛": "M","麦": "M","曼": "M","梅": "M","玫": "M","梦": "M","米": "M","密": "M","眠": "M","明": "M","摩": "M","末": "M","莫": "M","墨": "M","慕": "M","穆": "M",
    "娜": "N","奈": "N","能": "N","妮": "N","尼": "N","年": "N","涅": "N","宁": "N","牛": "N","努": "N","诺": "N",
    "欧": "O",
    "帕": "P","潘": "P","泡": "P","佩": "P","彭": "P","皮": "P","片": "P","平": "P","珀": "P","普": "P",
    "七": "Q","齐": "Q","祈": "Q","千": "Q","前": "Q","乔": "Q","琴": "Q","青": "Q","清": "Q","琼": "Q","秋": "Q","曲": "Q",
    "然": "R","热": "R","日": "R","蓉": "R","熔": "R","柔": "R","如": "R","锐": "R","瑞": "R","若": "R",
    "萨": "S","塞": "S","三": "S","桑": "S","瑟": "S","森": "S","沙": "S","山": "S","珊": "S","商": "S","赏": "S","绍": "S","蛇": "S","深": "S","神": "S","声": "S","圣": "S","诗": "S","石": "S","时": "S","史": "S","士": "S","收": "S","书": "S","蜀": "S","鼠": "S","霜": "S","水": "S","丝": "S","死": "S","四": "S","松": "S","苏": "S","素": "S","酸": "S","碎": "S","索": "S",
    "塔": "T","苔": "T","泰": "T","唐": "T","桃": "T","特": "T","天": "T","铁": "T","桐": "T","图": "T","推": "T","托": "T",
    "瓦": "W","万": "W","汪": "W","王": "W","威": "W","薇": "W","维": "W","苇": "W","尾": "W","卫": "W","温": "W","文": "W","乌": "W","无": "W","五": "W",
    "夕": "X","西": "X","希": "X","锡": "X","袭": "X","喜": "X","细": "X","夏": "X","先": "X","咸": "X","香": "X","萧": "X","小": "X","楔": "X","谢": "X","辛": "X","星": "X","行": "X","熊": "X","修": "X","秀": "X","虚": "X","徐": "X","许": "X","绪": "X","雪": "X",
    "崖": "Y","雅": "Y","亚": "Y","烟": "Y","炎": "Y","燕": "Y","杨": "Y","洋": "Y","伊": "Y","依": "Y","银": "Y","鹰": "Y","荧": "Y","影": "Y","永": "Y","幽": "Y","尤": "Y","游": "Y","雨": "Y","玉": "Y","郁": "Y","月": "Y","云": "Y",
    "扎": "Z","战": "Z","张": "Z","哲": "Z","针": "Z","征": "Z","芝": "Z","知": "Z","志": "Z","中": "Z","重": "Z","宙": "Z","竹": "Z","铸": "Z","追": "Z","梓": "Z","紫": "Z","宗": "Z","祖": "Z","最": "Z",
}

def _pinyin_initial(ch: str) -> str:
    """Return the pinyin first letter of a Chinese character.

    Uses pypinyin if available, falls back to embedded lookup.
    """
    if not ('\u4e00' <= ch <= '\u9fff'):
        return "#"
    try:
        from pypinyin import pinyin, Style
        result = pinyin(ch, style=Style.FIRST_LETTER)
        if result and result[0]:
            return result[0][0].upper()
    except ImportError:
        pass
    return _PINYIN_INITIALS.get(ch, "#")

