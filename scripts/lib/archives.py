"""Operator archive extraction: handbook data, modules, voices, records."""
from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from pathlib import Path

from .parser import find_story_file, safe_name, crlf, parse_dialog
from .pinyin import pinyin_initial


# Alter voice split mapping: base char_id → [(alter_char_id, variant_index)]
ALTER_VOICE_SPLIT: dict[str, list[tuple[str, int]]] = {
    "char_002_amiya": [("char_002_amiya", 0), ("char_1001_amiya2", 1), ("char_1037_amiya3", 2)],
}

# Known alter professions (not in character_table for older data versions)
ALTER_PROFESSIONS: dict[str, str] = {
    "char_1001_amiya2": "近卫",
    "char_1037_amiya3": "医疗",
}

# Profession display names
prof_cn = {"CASTER": "术师", "WARRIOR": "近卫", "MEDIC": "医疗",
           "SNIPER": "狙击", "TANK": "重装", "SUPPORT": "辅助",
           "SPECIAL": "特种", "PIONEER": "先锋"}


def extract_archives(data_dir: Path, output_dir: Path) -> None:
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
        for base_id, splits in ALTER_VOICE_SPLIT.items():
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
        write_one_archive(char_id, op_name, story_items, None, chars, archive_dir,
                           written_names, prof_cn, module_text, record_by_char, story_dir,
                           ALTER_PROFESSIONS, equip_dict, char_equip, voice_data)
        count += 1

        # Write alter forms
        for patch_id in sorted(patch_targets):
            pinfo = chars.get(patch_id, {})
            pname = pinfo.get("name", op_name) if isinstance(pinfo, dict) else op_name
            write_one_archive(patch_id, pname, story_items, patch_id, chars, archive_dir,
                               written_names, prof_cn, module_text, record_by_char, story_dir,
                               ALTER_PROFESSIONS, equip_dict, char_equip, voice_data)
            count += 1

    print(f"  干员档案: {count} operators")

    # Build 合集版/干员: operator archive + appended operator records
    build_collected_operators(output_dir)


def build_collected_operators(output_dir: Path) -> None:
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


def write_one_archive(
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
            txt_file = find_story_file(story_dir, rec["path"])
            if txt_file:
                content = txt_file.read_text("utf-8", errors="replace")
                dialog = parse_dialog(content)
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

    file_name = f"{safe_name(display_name)}_{char_id}.txt"
    text = crlf("\r\n".join(lines) + "\r\n")
    (archive_dir / file_name).write_text(text, "utf-8", newline="")
