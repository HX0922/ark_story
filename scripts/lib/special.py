"""Special OBT content and activity extras extraction."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .parser import parse_dialog, crlf, safe_name


# Special activity directories → (category, subdir_path)
SPECIAL_ACT_DIRS = {
    "act1lock": ("特殊", "02.荷谟伊智境"),
    "act3fun": ("特殊", "00.四月辑录/03.狂弹要塞！罗德大兵集结"),
    "act4fun": ("特殊", "00.四月辑录/04.主播U：全能系美少女"),
    "act5fun": ("特殊", "00.四月辑录/05.好得不能再好了！泰拉投资大师课"),
    "act5d1": ("特殊", "01.危机合约"),
    "act6fun": ("特殊", "00.四月辑录/06.ARKnoNIGHTS"),
    "act7fun": ("特殊", "00.四月辑录/07.Rhodes Island Epic 黑色博士坠落"),
    "act8d2": ("特殊", "00.四月辑录/01.断罪者的挑战状"),
    "act12d6": ("特殊", "06.集成战略/00.刻俄柏的灰蕈迷境"),
    "act17d1": ("特殊", "03.多维合作"),
    "act17d7": ("特殊", "00.四月辑录/02.泰拉 说唱之夜！"),
    "act1vautochess": ("特殊", "05.卫戍协议"),
}

# Skip these activity directories entirely
SKIP_ACT_DIRS = {
    "bossrush", "guide", "ref", "training", "traininglevel",
    "battleavg", "uiavg", "mark",
    "act1sandbox",
}

# Scene name mapping for special activities: act_dir -> {filename_stem: scene_name}
SPECIAL_SCENE_NAMES = {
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
    "act5d1": {
        "ui_act5d1_cc": "02.危机合约介绍",
    },
    "act6fun": {
        "level_act6fun_entry": "01.意外的救援",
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


def extract_activity_extras(story_dir: Path, overview_dir: Path, collected_dir: Path,
                            chapter_info: dict, review_path: Path) -> None:
    """Scan activity dirs for hidden/st files not in review_table, add as SP scenes."""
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
        if act in SKIP_ACT_DIRS:
            continue

        # Determine correct category for this activity
        if act in SPECIAL_ACT_DIRS:
            sp_cat, sp_subdir = SPECIAL_ACT_DIRS[act]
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
            is_mapped = (sp_cat is not None and act in SPECIAL_SCENE_NAMES
                         and fpath.stem in SPECIAL_SCENE_NAMES[act])
            extras_classified.append((fpath, title, is_mapped))

        # Count mapped files to offset unmapped numbering
        mapped_count = sum(1 for _, _, m in extras_classified if m)
        next_unmapped = max_num + mapped_count + 1  # after existing + mapped

        for fpath, title, is_mapped in extras_classified:
            # Strip common prefixes like "隐藏AVG1 " from titles
            clean_title = re.sub(r'^隐藏AVG\d+\s*', '', title)
            if is_mapped:
                clean_title = SPECIAL_SCENE_NAMES[act][fpath.stem]

            if sp_cat is not None:
                if is_mapped:
                    safe_title = clean_title  # already includes NN. prefix from mapping
                else:
                    safe_title = f"{next_unmapped:02d}.{clean_title}"
                    next_unmapped += 1
            else:
                safe_title = f"{next_unmapped:02d}.SP_{clean_title}"
                next_unmapped += 1

            dialog = parse_dialog(fpath.read_text('utf-8', errors='replace'))
            if not dialog: continue

            scene_text = crlf(f"\r\n\r\n{safe_title}\r\n\r\n" + "\r\n".join(dialog) + "\r\n")
            cov_dir.mkdir(parents=True, exist_ok=True)
            (cov_dir / f"{safe_name(safe_title)}.txt").write_text(scene_text, 'utf-8', newline='')

            # Append to collected edition
            collect_path = col_dir / f"{safe_name(ch_name)}.txt"
            if collect_path.exists():
                existing_text = collect_path.read_text('utf-8', errors='replace')
                append_text = f"\r\n{safe_title}\r\n\r\n" + "\r\n".join(dialog) + "\r\n"
                collect_path.write_text(existing_text.rstrip('\r\n') + append_text, 'utf-8', newline='')

            total_extra += 1

    if total_extra > 0:
        print(f"    活动额外场景: {total_extra} scenes")


# Mapping: obt subdir → (display name, numbering prefix)
special_dirs = {
    "rogue": ("集成战略", "06"),
    "roguelike": ("集成战略", "06"),
    "rune": ("危机合约", "01"),
    "sandboxperm": ("生息演算", "07"),
    "legion": ("保全派驻", "04"),
    "record": ("主线", ""),
}

# Content-based name mapping (built from sample comparison)
SPECIAL_NAME_MAP = {
    "01.level_rogue1_ending_1": "06.集成战略/01.傀影与猩红孤钻/02.舞会终场",
    "02.ui_rune_overall_cc": "01.危机合约/01.危机合约",
    "03.ui_rune_season_0_1_cc": "01.危机合约/03.荒芜行动",
    "02.level_rogue1_ending_2": "06.集成战略/01.傀影与猩红孤钻/03.滑稽喜剧",
    "03.level_rogue1_ending_3": "06.集成战略/01.傀影与猩红孤钻/04.盛大揭幕",
    "04.level_rogue1_ending_4": "06.集成战略/01.傀影与猩红孤钻/05.沉默之章",
    "05.level_rogue1_entry": "06.集成战略/01.傀影与猩红孤钻/01.序章",
    "12.level_rogue2_ending_1": "06.集成战略/02.水月与深蓝之树/02.平凡即是喜乐",
    "13.level_rogue2_ending_2": "06.集成战略/02.水月与深蓝之树/03.静谧时代",
    "14.level_rogue2_ending_3": "06.集成战略/02.水月与深蓝之树/04.息潮的代价",
    "15.level_rogue2_ending_4": "06.集成战略/02.水月与深蓝之树/05.如星空般深蓝",
    "16.level_rogue2_entry": "06.集成战略/02.水月与深蓝之树/01.序章",
    "17.level_rogue3_ending_1": "06.集成战略/03.探索者的银凇止境/02.越过群山",
    "18.level_rogue3_ending_2": "06.集成战略/03.探索者的银凇止境/03.直至冬夜降临",
    "19.level_rogue3_ending_3": "06.集成战略/03.探索者的银凇止境/04.自深处的一瞥",
    "20.level_rogue3_ending_4": "06.集成战略/03.探索者的银凇止境/05.终始",
    "21.level_rogue3_entry": "06.集成战略/03.探索者的银凇止境/01.序章",
    "22.level_rogue4_ending_2": "06.集成战略/04.萨卡兹的无终奇语/03.双王记",
    "23.level_rogue4_ending_1": "06.集成战略/04.萨卡兹的无终奇语/02.憧憬未来",
    "24.level_rogue4_ending_3": "06.集成战略/04.萨卡兹的无终奇语/04.天使之城",
    "26.level_rogue4_ending_4": "06.集成战略/04.萨卡兹的无终奇语/05.遁入阇那",
    "27.level_rogue4_ending_5": "06.集成战略/04.萨卡兹的无终奇语/06.无瑕之日",
    "28.level_rogue4_entry": "06.集成战略/04.萨卡兹的无终奇语/01.序章",
    "33.level_rogue5_ending_1": "06.集成战略/05.岁的界园志异/02.依律镇抚",
    "34.level_rogue5_ending_2": "06.集成战略/05.岁的界园志异/03.长卷留痕",
    "35.level_rogue5_ending_3": "06.集成战略/05.岁的界园志异/04.黑白入玄",
    "36.level_rogue5_ending_4": "06.集成战略/05.岁的界园志异/05.无中生有",
    "37.level_rogue5_ending_5": "06.集成战略/05.岁的界园志异/06.落子无悔",
    "38.level_rogue5_entry": "06.集成战略/05.岁的界园志异/01.序章",
    "39.level_rogue6_entry": "06.集成战略/06.沉沦者的黑流树海/01.序章",
    "40.level_rogue6_ending_1": "06.集成战略/06.沉沦者的黑流树海/02.结局1",
    "41.level_rogue6_ending_2": "06.集成战略/06.沉沦者的黑流树海/03.结局2",
    "42.level_rogue6_ending_3": "06.集成战略/06.沉沦者的黑流树海/04.结局3",
    "69.sandbox_1_ending_1": "07.生息演算/01.沙中之火/02.结局1",
    "70.sandbox_1_ending_2": "07.生息演算/01.沙中之火/03.结局2",
    "71.sandbox_1_ending_3": "07.生息演算/01.沙中之火/04.结局3",
    "72.sandbox_1_entry": "07.生息演算/01.沙中之火/01.沙中之火",
    "73.sandbox_2_entry": "07.生息演算/02.沙洲遗闻/01.初来乍到",
    "74.sandbox_2_ending_1": "07.生息演算/02.沙洲遗闻/02.见证往昔",
    "75.sandbox_2_ending_2": "07.生息演算/02.沙洲遗闻/03.寻宝与援兵",
    "76.sandbox_2_ending_3": "07.生息演算/02.沙洲遗闻/04.阿尔萨兰的秘密",
    "77.sandbox_2_ending_4": "07.生息演算/02.沙洲遗闻/05.和平的回归",
    "01.system_legion_01": "04.保全派驻/01.保全派驻",
    "25.endbook_rogue_2_1_1": "06.集成战略/02.水月与深蓝之树/编录/平凡即是喜乐_刻时碑林Part I",
    "26.endbook_rogue_2_1_2": "06.集成战略/02.水月与深蓝之树/编录/平凡即是喜乐_刻时碑林Part II",
    "27.endbook_rogue_2_1_3": "06.集成战略/02.水月与深蓝之树/编录/平凡即是喜乐_刻时碑林Part III",
    "28.endbook_rogue_2_2_1": "06.集成战略/02.水月与深蓝之树/编录/静谧时代_刻时碑林Part I",
    "29.endbook_rogue_2_2_2": "06.集成战略/02.水月与深蓝之树/编录/静谧时代_刻时碑林Part II",
    "30.endbook_rogue_2_2_3": "06.集成战略/02.水月与深蓝之树/编录/静谧时代_刻时碑林Part III",
    "31.endbook_rogue_2_3_1": "06.集成战略/02.水月与深蓝之树/编录/息潮的代价_刻时碑林Part I",
    "32.endbook_rogue_2_3_2": "06.集成战略/02.水月与深蓝之树/编录/息潮的代价_刻时碑林Part II",
    "33.endbook_rogue_2_3_3": "06.集成战略/02.水月与深蓝之树/编录/息潮的代价_刻时碑林Part III",
    "34.endbook_rogue_2_4_1": "06.集成战略/02.水月与深蓝之树/编录/如星空般深蓝_刻时碑林Part I",
    "35.endbook_rogue_2_4_2": "06.集成战略/02.水月与深蓝之树/编录/如星空般深蓝_刻时碑林Part II",
    "36.endbook_rogue_2_4_3": "06.集成战略/02.水月与深蓝之树/编录/如星空般深蓝_刻时碑林Part III",
    "74.endbook_rogue_3_1_1": "06.集成战略/03.探索者的银凇止境/编录/越过群山_边缘历史集Part I",
    "75.endbook_rogue_3_1_2": "06.集成战略/03.探索者的银凇止境/编录/越过群山_边缘历史集Part II",
    "76.endbook_rogue_3_1_3": "06.集成战略/03.探索者的银凇止境/编录/越过群山_边缘历史集Part III",
    "77.endbook_rogue_3_1_4": "06.集成战略/03.探索者的银凇止境/编录/越过群山_边缘历史集Part IV",
    "78.endbook_rogue_3_2_1": "06.集成战略/03.探索者的银凇止境/编录/直至冬夜降临_边缘历史集Part I",
    "79.endbook_rogue_3_2_2": "06.集成战略/03.探索者的银凇止境/编录/直至冬夜降临_边缘历史集Part II",
    "80.endbook_rogue_3_2_3": "06.集成战略/03.探索者的银凇止境/编录/直至冬夜降临_边缘历史集Part III",
    "81.endbook_rogue_3_2_4": "06.集成战略/03.探索者的银凇止境/编录/直至冬夜降临_边缘历史集Part IV",
    "82.endbook_rogue_3_3_1": "06.集成战略/03.探索者的银凇止境/编录/自深处的一瞥_边缘历史集Part I",
    "83.endbook_rogue_3_3_2": "06.集成战略/03.探索者的银凇止境/编录/自深处的一瞥_边缘历史集Part II",
    "84.endbook_rogue_3_3_3": "06.集成战略/03.探索者的银凇止境/编录/自深处的一瞥_边缘历史集Part III",
    "85.endbook_rogue_3_3_4": "06.集成战略/03.探索者的银凇止境/编录/自深处的一瞥_边缘历史集Part IV",
    "86.endbook_rogue_3_4_1": "06.集成战略/03.探索者的银凇止境/编录/终始_边缘历史集Part I",
    "87.endbook_rogue_3_4_2": "06.集成战略/03.探索者的银凇止境/编录/终始_边缘历史集Part II",
    "88.endbook_rogue_3_4_3": "06.集成战略/03.探索者的银凇止境/编录/终始_边缘历史集Part III",
    "89.endbook_rogue_3_4_4": "06.集成战略/03.探索者的银凇止境/编录/终始_边缘历史集Part IV",
    "114.endbook_rogue_4_1_1": "06.集成战略/04.萨卡兹的无终奇语/编录/憧憬未来_预言诗篇Part I",
    "115.endbook_rogue_4_1_2": "06.集成战略/04.萨卡兹的无终奇语/编录/憧憬未来_预言诗篇Part II",
    "116.endbook_rogue_4_1_3": "06.集成战略/04.萨卡兹的无终奇语/编录/憧憬未来_预言诗篇Part III",
    "117.endbook_rogue_4_1_4": "06.集成战略/04.萨卡兹的无终奇语/编录/憧憬未来_预言诗篇Part IV",
    "118.endbook_rogue_4_2_1": "06.集成战略/04.萨卡兹的无终奇语/编录/双王记_预言诗篇Part I",
    "119.endbook_rogue_4_2_2": "06.集成战略/04.萨卡兹的无终奇语/编录/双王记_预言诗篇Part II",
    "120.endbook_rogue_4_2_3": "06.集成战略/04.萨卡兹的无终奇语/编录/双王记_预言诗篇Part III",
    "121.endbook_rogue_4_2_4": "06.集成战略/04.萨卡兹的无终奇语/编录/双王记_预言诗篇Part IV",
    "122.endbook_rogue_4_3_1": "06.集成战略/04.萨卡兹的无终奇语/编录/天使之城_预言诗篇Part I",
    "123.endbook_rogue_4_3_2": "06.集成战略/04.萨卡兹的无终奇语/编录/天使之城_预言诗篇Part II",
    "124.endbook_rogue_4_3_3": "06.集成战略/04.萨卡兹的无终奇语/编录/天使之城_预言诗篇Part III",
    "125.endbook_rogue_4_3_4": "06.集成战略/04.萨卡兹的无终奇语/编录/天使之城_预言诗篇Part IV",
    "126.endbook_rogue_4_4_1": "06.集成战略/04.萨卡兹的无终奇语/编录/遁入阇那_预言诗篇Part I",
    "127.endbook_rogue_4_4_2": "06.集成战略/04.萨卡兹的无终奇语/编录/遁入阇那_预言诗篇Part II",
    "128.endbook_rogue_4_4_3": "06.集成战略/04.萨卡兹的无终奇语/编录/遁入阇那_预言诗篇Part III",
    "129.endbook_rogue_4_4_4": "06.集成战略/04.萨卡兹的无终奇语/编录/遁入阇那_预言诗篇Part IV",
    "130.endbook_rogue_4_5_1": "06.集成战略/04.萨卡兹的无终奇语/编录/无瑕之日_预言诗篇Part I",
    "131.endbook_rogue_4_5_2": "06.集成战略/04.萨卡兹的无终奇语/编录/无瑕之日_预言诗篇Part II",
    "132.endbook_rogue_4_5_3": "06.集成战略/04.萨卡兹的无终奇语/编录/无瑕之日_预言诗篇Part III",
    "133.endbook_rogue_4_5_4": "06.集成战略/04.萨卡兹的无终奇语/编录/无瑕之日_预言诗篇Part IV",
    "158.endbook_rogue_5_1_1": "06.集成战略/05.岁的界园志异/编录/依律镇抚_界园秘辛Part I",
    "159.endbook_rogue_5_1_2": "06.集成战略/05.岁的界园志异/编录/依律镇抚_界园秘辛Part II",
    "160.endbook_rogue_5_1_3": "06.集成战略/05.岁的界园志异/编录/依律镇抚_界园秘辛Part III",
    "161.endbook_rogue_5_1_4": "06.集成战略/05.岁的界园志异/编录/依律镇抚_界园秘辛Part IV",
    "162.endbook_rogue_5_2_1": "06.集成战略/05.岁的界园志异/编录/长卷留痕_界园秘辛Part I",
    "163.endbook_rogue_5_2_2": "06.集成战略/05.岁的界园志异/编录/长卷留痕_界园秘辛Part II",
    "164.endbook_rogue_5_2_3": "06.集成战略/05.岁的界园志异/编录/长卷留痕_界园秘辛Part III",
    "165.endbook_rogue_5_2_4": "06.集成战略/05.岁的界园志异/编录/长卷留痕_界园秘辛Part IV",
    "166.endbook_rogue_5_3_1": "06.集成战略/05.岁的界园志异/编录/黑白入玄_界园秘辛Part I",
    "167.endbook_rogue_5_3_2": "06.集成战略/05.岁的界园志异/编录/黑白入玄_界园秘辛Part II",
    "168.endbook_rogue_5_3_3": "06.集成战略/05.岁的界园志异/编录/黑白入玄_界园秘辛Part III",
    "169.endbook_rogue_5_3_4": "06.集成战略/05.岁的界园志异/编录/黑白入玄_界园秘辛Part IV",
    "170.endbook_rogue_5_4_1": "06.集成战略/05.岁的界园志异/编录/无中生有_界园秘辛Part I",
    "171.endbook_rogue_5_4_2": "06.集成战略/05.岁的界园志异/编录/无中生有_界园秘辛Part II",
    "172.endbook_rogue_5_4_3": "06.集成战略/05.岁的界园志异/编录/无中生有_界园秘辛Part III",
    "173.endbook_rogue_5_4_4": "06.集成战略/05.岁的界园志异/编录/无中生有_界园秘辛Part IV",
    "174.endbook_rogue_5_5_1": "06.集成战略/05.岁的界园志异/编录/落子无悔_界园秘辛Part I",
    "175.endbook_rogue_5_5_2": "06.集成战略/05.岁的界园志异/编录/落子无悔_界园秘辛Part II",
    "176.endbook_rogue_5_5_3": "06.集成战略/05.岁的界园志异/编录/落子无悔_界园秘辛Part III",
    "177.endbook_rogue_5_5_4": "06.集成战略/05.岁的界园志异/编录/落子无悔_界园秘辛Part IV",
    "202.endbook_rogue_6_1_1": "06.集成战略/06.沉沦者的黑流树海/编录/结局1_分形索引Part I",
    "203.endbook_rogue_6_1_2": "06.集成战略/06.沉沦者的黑流树海/编录/结局1_分形索引Part II",
    "204.endbook_rogue_6_1_3": "06.集成战略/06.沉沦者的黑流树海/编录/结局1_分形索引Part III",
    "205.endbook_rogue_6_2_1": "06.集成战略/06.沉沦者的黑流树海/编录/结局2_分形索引Part I",
    "206.endbook_rogue_6_2_2": "06.集成战略/06.沉沦者的黑流树海/编录/结局2_分形索引Part II",
    "207.endbook_rogue_6_2_3": "06.集成战略/06.沉沦者的黑流树海/编录/结局2_分形索引Part III",
    "208.endbook_rogue_6_3_1": "06.集成战略/06.沉沦者的黑流树海/编录/结局3_分形索引Part I",
    "209.endbook_rogue_6_3_2": "06.集成战略/06.沉沦者的黑流树海/编录/结局3_分形索引Part II",
    "210.endbook_rogue_6_3_3": "06.集成战略/06.沉沦者的黑流树海/编录/结局3_分形索引Part III",
}


def extract_special_obt(story_dir: Path, overview_dir: Path, collected_dir: Path) -> None:
    """Extract special content from obt/ subdirectories."""
    obt = story_dir / "obt"
    if not obt.exists():
        return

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
            mapped = SPECIAL_NAME_MAP.get(safe_title)
            # Also check if any alternative prefix maps to this scene_name
            if not mapped:
                for alt_prefix in range(1, 100):
                    alt_key = f"{alt_prefix:02d}.{scene_name}"
                    alt_mapped = SPECIAL_NAME_MAP.get(alt_key)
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
            dialog = parse_dialog(content)
            if not dialog:
                continue
            scene_text = crlf(f"\r\n\r\n{safe_title}\r\n\r\n" + "\r\n".join(dialog) + "\r\n")
            (file_cov_dir / f"{safe_name(safe_title)}.txt").write_text(scene_text, "utf-8", newline="")

            # Handle duplicate mappings: same source → multiple output names
            base_stem = scene_name
            for alt_prefix in range(1, 100):
                alt_key = f"{alt_prefix:02d}.{base_stem}"
                if alt_key == safe_title:
                    continue
                alt_mapped = SPECIAL_NAME_MAP.get(alt_key)
                if alt_mapped:
                    alt_parts = alt_mapped.split("/")
                    alt_title = alt_parts[-1]
                    alt_dir = os.path.dirname(alt_mapped)
                    if alt_dir:
                        alt_cov_dir = overview_dir / "特殊" / alt_dir
                    else:
                        alt_cov_dir = cov_dir
                    alt_cov_dir.mkdir(parents=True, exist_ok=True)
                    alt_text = crlf(f"\r\n\r\n{alt_title}\r\n\r\n" + "\r\n".join(dialog) + "\r\n")
                    (alt_cov_dir / f"{safe_name(alt_title)}.txt").write_text(alt_text, "utf-8", newline="")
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
            collect_text = crlf("\r\n".join(collect_lines) + "\r\n")
            (col_dir / f"{safe_name(col_name)}.txt").write_text(collect_text, "utf-8", newline="")

    if special_count > 0:
        print(f"    特殊(obt): {special_count} scenes")
