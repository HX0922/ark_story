"""Special OBT content and activity extras extraction."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from scripts.parser import parse_dialog, crlf, safe_name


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
        "level_act12d6_entry": "00.序章",
        "level_act12d6_ending_1": "01.迷尘幻梦",
        "level_act12d6_ending_2": "02.茫然行者",
        "level_act12d6_ending_3": "03.归于荒野",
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

            scene_text = crlf(f"{safe_title}\r\n\r\n" + "\r\n".join(dialog) + "\r\n")
            cov_dir.mkdir(parents=True, exist_ok=True)
            (cov_dir / f"{safe_name(safe_title)}.txt").write_text(scene_text, 'utf-8', newline='')

            # Append to collected edition.
            # For multi-level ch_name like "00.四月辑录/01.断罪者的挑战状" →
            # merge into a single top-level file "00.四月辑录.txt".
            # For seasons under "06.集成战略/NN.季节" → use per-season file
            # "06.集成战略_季节.txt" to match the obt/rogue split.
            if "/" in ch_name:
                top, sub = ch_name.split("/", 1)
                if top == "06.集成战略" and sub:
                    season = sub
                    if "." in season:
                        season = season.split(".", 1)[1]
                    col_name = f"{top}_{season}"
                else:
                    col_name = top
            else:
                col_name = ch_name
            act_col_path = col_dir / f"{safe_name(col_name)}.txt"
            if act_col_path.exists():
                existing_text = act_col_path.read_text("utf-8", errors="replace")
                append_text = f"\r\n\r\n{safe_title}\r\n\r\n" + "\r\n".join(dialog) + "\r\n"
                act_col_path.write_text(existing_text.rstrip("\r\n") + append_text, "utf-8", newline="")
            else:
                collect_text = crlf(f"《{col_name}》\r\n\r\n{safe_title}\r\n\r\n" + "\r\n".join(dialog) + "\r\n")
                act_col_path.write_text(collect_text, "utf-8", newline="")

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
    "record": ("主线补充", "08"),
}

# Content-based name mapping (built from sample comparison)
SPECIAL_NAME_MAP = {
    "01.month_chat_rogue_1_1_1": "06.集成战略/01.傀影与猩红孤钻/月度小队/01.卡兹戴尔联谊会_Part I",
    "02.month_chat_rogue_1_1_2": "06.集成战略/01.傀影与猩红孤钻/月度小队/01.卡兹戴尔联谊会_Part II",
    "03.month_chat_rogue_1_1_3": "06.集成战略/01.傀影与猩红孤钻/月度小队/01.卡兹戴尔联谊会_Part III",
    "04.month_chat_rogue_1_2_1": "06.集成战略/01.傀影与猩红孤钻/月度小队/02.年长与新生_Part I",
    "05.month_chat_rogue_1_2_2": "06.集成战略/01.傀影与猩红孤钻/月度小队/02.年长与新生_Part II",
    "06.month_chat_rogue_1_2_3": "06.集成战略/01.傀影与猩红孤钻/月度小队/02.年长与新生_Part III",
    "07.month_chat_rogue_1_3_1": "06.集成战略/01.傀影与猩红孤钻/月度小队/03.超级叙拉古人_Part I",
    "08.month_chat_rogue_1_3_2": "06.集成战略/01.傀影与猩红孤钻/月度小队/03.超级叙拉古人_Part II",
    "09.month_chat_rogue_1_3_3": "06.集成战略/01.傀影与猩红孤钻/月度小队/03.超级叙拉古人_Part III",
    "10.month_chat_rogue_1_4_1": "06.集成战略/01.傀影与猩红孤钻/月度小队/04.荒野大爆炸_Part I",
    "11.month_chat_rogue_1_4_2": "06.集成战略/01.傀影与猩红孤钻/月度小队/04.荒野大爆炸_Part II",
    "12.month_chat_rogue_1_4_3": "06.集成战略/01.傀影与猩红孤钻/月度小队/04.荒野大爆炸_Part III",
    "13.month_chat_rogue_1_5_1": "06.集成战略/01.傀影与猩红孤钻/月度小队/05.阿达克利斯向前冲_Part I",
    "14.month_chat_rogue_1_5_2": "06.集成战略/01.傀影与猩红孤钻/月度小队/05.阿达克利斯向前冲_Part II",
    "15.month_chat_rogue_1_5_3": "06.集成战略/01.傀影与猩红孤钻/月度小队/05.阿达克利斯向前冲_Part III",
    "16.month_chat_rogue_1_6_1": "06.集成战略/01.傀影与猩红孤钻/月度小队/06.直到春天来临_Part I",
    "17.month_chat_rogue_1_6_2": "06.集成战略/01.傀影与猩红孤钻/月度小队/06.直到春天来临_Part II",
    "18.month_chat_rogue_1_6_3": "06.集成战略/01.傀影与猩红孤钻/月度小队/06.直到春天来临_Part III",
    "19.month_chat_rogue_1_7_1": "06.集成战略/01.傀影与猩红孤钻/月度小队/07.今日下午茶_Part I",
    "20.month_chat_rogue_1_7_2": "06.集成战略/01.傀影与猩红孤钻/月度小队/07.今日下午茶_Part II",
    "21.month_chat_rogue_1_7_3": "06.集成战略/01.傀影与猩红孤钻/月度小队/07.今日下午茶_Part III",
    "22.month_chat_rogue_1_8_1": "06.集成战略/01.傀影与猩红孤钻/月度小队/08.临时搭伙_Part I",
    "23.month_chat_rogue_1_8_2": "06.集成战略/01.傀影与猩红孤钻/月度小队/08.临时搭伙_Part II",
    "24.month_chat_rogue_1_8_3": "06.集成战略/01.傀影与猩红孤钻/月度小队/08.临时搭伙_Part III",
    "01.level_rogue1_ending_1": "06.集成战略/01.傀影与猩红孤钻/01.舞会终场",
    "02.ui_rune_overall_cc": "01.危机合约/01.危机合约",
    "03.ui_rune_season_0_1_cc": "01.危机合约/03.荒芜行动",
    "02.level_rogue1_ending_2": "06.集成战略/01.傀影与猩红孤钻/02.滑稽喜剧",
    "03.level_rogue1_ending_3": "06.集成战略/01.傀影与猩红孤钻/03.盛大揭幕",
    "04.level_rogue1_ending_4": "06.集成战略/01.傀影与猩红孤钻/04.沉默之章",
    "05.level_rogue1_entry": "06.集成战略/01.傀影与猩红孤钻/00.序章",
    "12.level_rogue2_ending_1": "06.集成战略/02.水月与深蓝之树/01.平凡即是喜乐",
    "13.level_rogue2_ending_2": "06.集成战略/02.水月与深蓝之树/02.静谧时代",
    "14.level_rogue2_ending_3": "06.集成战略/02.水月与深蓝之树/03.息潮的代价",
    "15.level_rogue2_ending_4": "06.集成战略/02.水月与深蓝之树/04.如星空般深蓝",
    "16.level_rogue2_entry": "06.集成战略/02.水月与深蓝之树/00.序章",
    "17.level_rogue3_ending_1": "06.集成战略/03.探索者的银凇止境/01.越过群山",
    "18.level_rogue3_ending_2": "06.集成战略/03.探索者的银凇止境/02.直至冬夜降临",
    "19.level_rogue3_ending_3": "06.集成战略/03.探索者的银凇止境/03.自深处的一瞥",
    "20.level_rogue3_ending_4": "06.集成战略/03.探索者的银凇止境/04.终始",
    "21.level_rogue3_entry": "06.集成战略/03.探索者的银凇止境/00.序章",
    "24.level_rogue4_ending_2": "06.集成战略/04.萨卡兹的无终奇语/02.双王记",
    "23.level_rogue4_ending_1": "06.集成战略/04.萨卡兹的无终奇语/01.憧憬未来",
    "25.level_rogue4_ending_3": "06.集成战略/04.萨卡兹的无终奇语/03.天使之城",
    "26.level_rogue4_ending_4": "06.集成战略/04.萨卡兹的无终奇语/04.遁入阇那",
    "27.level_rogue4_ending_5": "06.集成战略/04.萨卡兹的无终奇语/05.无瑕之日",
    "28.level_rogue4_entry": "06.集成战略/04.萨卡兹的无终奇语/00.序章",
    "33.level_rogue5_ending_1": "06.集成战略/05.岁的界园志异/01.依律镇抚",
    "34.level_rogue5_ending_2": "06.集成战略/05.岁的界园志异/02.长卷留痕",
    "35.level_rogue5_ending_3": "06.集成战略/05.岁的界园志异/03.黑白入玄",
    "36.level_rogue5_ending_4": "06.集成战略/05.岁的界园志异/04.无中生有",
    "37.level_rogue5_ending_5": "06.集成战略/05.岁的界园志异/05.落子无悔",
    "38.level_rogue5_entry": "06.集成战略/05.岁的界园志异/00.序章",
    "46.level_rogue6_entry": "06.集成战略/06.沉沦者的黑流树海/00.序章",
    "42.level_rogue6_ending_1": "06.集成战略/06.沉沦者的黑流树海/01.强制重启",
    "43.level_rogue6_ending_2": "06.集成战略/06.沉沦者的黑流树海/02.维度重构",
    "44.level_rogue6_ending_3": "06.集成战略/06.沉沦者的黑流树海/03.纠缠，调和",
    "45.level_rogue6_ending_4": "06.集成战略/06.沉沦者的黑流树海/04.旧日重燃",
    "67.sandbox_1_1": "07.生息演算/01.沙中之火/01.水晶遗迹",
    "69.sandbox_1_ending_1": "07.生息演算/01.沙中之火/02.结局1",
    "70.sandbox_1_ending_2": "07.生息演算/01.沙中之火/03.结局2",
    "71.sandbox_1_ending_3": "07.生息演算/01.沙中之火/04.结局3",
    "72.sandbox_1_entry": "07.生息演算/01.沙中之火/00.沙中之火",
    "73.sandbox_2_entry": "07.生息演算/02.沙洲遗闻/01.初来乍到",
    "74.sandbox_2_ending_1": "07.生息演算/02.沙洲遗闻/02.见证往昔",
    "75.sandbox_2_ending_2": "07.生息演算/02.沙洲遗闻/03.寻宝与援兵",
    "76.sandbox_2_ending_3": "07.生息演算/02.沙洲遗闻/04.阿尔萨兰的秘密",
    "77.sandbox_2_ending_4": "07.生息演算/02.沙洲遗闻/05.和平的回归",
    "01.system_legion_01": "04.保全派驻/01.保全派驻",
    "37.month_chat_rogue_2_1_1": "06.集成战略/02.水月与深蓝之树/追忆映射/01.危险注药_Part I",
    "38.month_chat_rogue_2_1_2": "06.集成战略/02.水月与深蓝之树/追忆映射/01.危险注药_Part II",
    "39.month_chat_rogue_2_1_3": "06.集成战略/02.水月与深蓝之树/追忆映射/01.危险注药_Part III",
    "40.month_chat_rogue_2_2_1": "06.集成战略/02.水月与深蓝之树/追忆映射/02.提灯之人_Part I",
    "41.month_chat_rogue_2_2_2": "06.集成战略/02.水月与深蓝之树/追忆映射/02.提灯之人_Part II",
    "42.month_chat_rogue_2_2_3": "06.集成战略/02.水月与深蓝之树/追忆映射/02.提灯之人_Part III",
    "43.month_chat_rogue_2_3_1": "06.集成战略/02.水月与深蓝之树/追忆映射/03.守望者_Part I",
    "44.month_chat_rogue_2_3_2": "06.集成战略/02.水月与深蓝之树/追忆映射/03.守望者_Part II",
    "45.month_chat_rogue_2_3_3": "06.集成战略/02.水月与深蓝之树/追忆映射/03.守望者_Part III",
    "46.month_chat_rogue_2_4_1": "06.集成战略/02.水月与深蓝之树/追忆映射/04.星辰泡沫_Part I",
    "47.month_chat_rogue_2_4_2": "06.集成战略/02.水月与深蓝之树/追忆映射/04.星辰泡沫_Part II",
    "48.month_chat_rogue_2_4_3": "06.集成战略/02.水月与深蓝之树/追忆映射/04.星辰泡沫_Part III",
    "49.month_chat_rogue_2_5_1": "06.集成战略/02.水月与深蓝之树/追忆映射/05.自虚无中_Part I",
    "50.month_chat_rogue_2_5_2": "06.集成战略/02.水月与深蓝之树/追忆映射/05.自虚无中_Part II",
    "51.month_chat_rogue_2_5_3": "06.集成战略/02.水月与深蓝之树/追忆映射/05.自虚无中_Part III",
    "52.month_chat_rogue_2_6_1": "06.集成战略/02.水月与深蓝之树/追忆映射/06.海葬_Part I",
    "53.month_chat_rogue_2_6_2": "06.集成战略/02.水月与深蓝之树/追忆映射/06.海葬_Part II",
    "54.month_chat_rogue_2_6_3": "06.集成战略/02.水月与深蓝之树/追忆映射/06.海葬_Part III",
    "55.month_chat_rogue_2_7_1": "06.集成战略/02.水月与深蓝之树/追忆映射/07.碑文倒影_Part I",
    "56.month_chat_rogue_2_7_2": "06.集成战略/02.水月与深蓝之树/追忆映射/07.碑文倒影_Part II",
    "57.month_chat_rogue_2_7_3": "06.集成战略/02.水月与深蓝之树/追忆映射/07.碑文倒影_Part III",
    "58.month_chat_rogue_2_8_1": "06.集成战略/02.水月与深蓝之树/追忆映射/08.童年的终结_Part I",
    "59.month_chat_rogue_2_8_2": "06.集成战略/02.水月与深蓝之树/追忆映射/08.童年的终结_Part II",
    "60.month_chat_rogue_2_8_3": "06.集成战略/02.水月与深蓝之树/追忆映射/08.童年的终结_Part III",
    # rogue_3 monthrecord (idx 90-113, 8 months × 3 parts)
    "90.month_record_rogue_3_1_1": "06.集成战略/03.探索者的银凇止境/探索者档案/01.探足_Part I",
    "91.month_record_rogue_3_1_2": "06.集成战略/03.探索者的银凇止境/探索者档案/01.探足_Part II",
    "92.month_record_rogue_3_1_3": "06.集成战略/03.探索者的银凇止境/探索者档案/01.探足_Part III",
    "93.month_record_rogue_3_2_1": "06.集成战略/03.探索者的银凇止境/探索者档案/02.直视_Part I",
    "94.month_record_rogue_3_2_2": "06.集成战略/03.探索者的银凇止境/探索者档案/02.直视_Part II",
    "95.month_record_rogue_3_2_3": "06.集成战略/03.探索者的银凇止境/探索者档案/02.直视_Part III",
    "96.month_record_rogue_3_3_1": "06.集成战略/03.探索者的银凇止境/探索者档案/03.告别_Part I",
    "97.month_record_rogue_3_3_2": "06.集成战略/03.探索者的银凇止境/探索者档案/03.告别_Part II",
    "98.month_record_rogue_3_3_3": "06.集成战略/03.探索者的银凇止境/探索者档案/03.告别_Part III",
    "99.month_record_rogue_3_4_1": "06.集成战略/03.探索者的银凇止境/探索者档案/04.未见终局_Part I",
    "100.month_record_rogue_3_4_2": "06.集成战略/03.探索者的银凇止境/探索者档案/04.未见终局_Part II",
    "101.month_record_rogue_3_4_3": "06.集成战略/03.探索者的银凇止境/探索者档案/04.未见终局_Part III",
    "102.month_record_rogue_3_5_1": "06.集成战略/03.探索者的银凇止境/探索者档案/05.没有终点的小径_Part I",
    "103.month_record_rogue_3_5_2": "06.集成战略/03.探索者的银凇止境/探索者档案/05.没有终点的小径_Part II",
    "104.month_record_rogue_3_5_3": "06.集成战略/03.探索者的银凇止境/探索者档案/05.没有终点的小径_Part III",
    "105.month_record_rogue_3_6_1": "06.集成战略/03.探索者的银凇止境/探索者档案/06.血脉_Part I",
    "106.month_record_rogue_3_6_2": "06.集成战略/03.探索者的银凇止境/探索者档案/06.血脉_Part II",
    "107.month_record_rogue_3_6_3": "06.集成战略/03.探索者的银凇止境/探索者档案/06.血脉_Part III",
    "108.month_record_rogue_3_7_1": "06.集成战略/03.探索者的银凇止境/探索者档案/07.使命_Part I",
    "109.month_record_rogue_3_7_2": "06.集成战略/03.探索者的银凇止境/探索者档案/07.使命_Part II",
    "110.month_record_rogue_3_7_3": "06.集成战略/03.探索者的银凇止境/探索者档案/07.使命_Part III",
    "111.month_record_rogue_3_8_1": "06.集成战略/03.探索者的银凇止境/探索者档案/08.恒在_Part I",
    "112.month_record_rogue_3_8_2": "06.集成战略/03.探索者的银凇止境/探索者档案/08.恒在_Part II",
    "113.month_record_rogue_3_8_3": "06.集成战略/03.探索者的银凇止境/探索者档案/08.恒在_Part III",
    # rogue_4 monthrecord (idx 134-157, 8 months × 3 parts)
    "134.month_record_rogue_4_1_1": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/01.新生代的创想_Part I",
    "135.month_record_rogue_4_1_2": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/01.新生代的创想_Part II",
    "136.month_record_rogue_4_1_3": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/01.新生代的创想_Part III",
    "137.month_record_rogue_4_2_1": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/02.带我进卡兹戴尔去_Part I",
    "138.month_record_rogue_4_2_2": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/02.带我进卡兹戴尔去_Part II",
    "139.month_record_rogue_4_2_3": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/02.带我进卡兹戴尔去_Part III",
    "140.month_record_rogue_4_3_1": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/03.提前述职_Part I",
    "141.month_record_rogue_4_3_2": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/03.提前述职_Part II",
    "142.month_record_rogue_4_3_3": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/03.提前述职_Part III",
    "143.month_record_rogue_4_4_1": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/04.非调谐回响的诗_Part I",
    "144.month_record_rogue_4_4_2": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/04.非调谐回响的诗_Part II",
    "145.month_record_rogue_4_4_3": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/04.非调谐回响的诗_Part III",
    "146.month_record_rogue_4_5_1": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/05.阿纳萨的路_Part I",
    "147.month_record_rogue_4_5_2": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/05.阿纳萨的路_Part II",
    "148.month_record_rogue_4_5_3": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/05.阿纳萨的路_Part III",
    "149.month_record_rogue_4_6_1": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/06.往诞律_Part I",
    "150.month_record_rogue_4_6_2": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/06.往诞律_Part II",
    "151.month_record_rogue_4_6_3": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/06.往诞律_Part III",
    "152.month_record_rogue_4_7_1": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/07.弯路的终点_Part I",
    "153.month_record_rogue_4_7_2": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/07.弯路的终点_Part II",
    "154.month_record_rogue_4_7_3": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/07.弯路的终点_Part III",
    "155.month_record_rogue_4_8_1": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/08.接触_Part I",
    "156.month_record_rogue_4_8_2": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/08.接触_Part II",
    "157.month_record_rogue_4_8_3": "06.集成战略/04.萨卡兹的无终奇语/讲述者列表/08.接触_Part III",
    # rogue_5 monthrecord (idx 178-201, 8 months × 3 parts)
    "178.month_record_rogue_5_1_1": "06.集成战略/05.岁的界园志异/游览者列表/01.忆峥嵘_Part I",
    "179.month_record_rogue_5_1_2": "06.集成战略/05.岁的界园志异/游览者列表/01.忆峥嵘_Part II",
    "180.month_record_rogue_5_1_3": "06.集成战略/05.岁的界园志异/游览者列表/01.忆峥嵘_Part III",
    "181.month_record_rogue_5_2_1": "06.集成战略/05.岁的界园志异/游览者列表/02.小玩意_Part I",
    "182.month_record_rogue_5_2_2": "06.集成战略/05.岁的界园志异/游览者列表/02.小玩意_Part II",
    "183.month_record_rogue_5_2_3": "06.集成战略/05.岁的界园志异/游览者列表/02.小玩意_Part III",
    "184.month_record_rogue_5_3_1": "06.集成战略/05.岁的界园志异/游览者列表/03.我见青山_Part I",
    "185.month_record_rogue_5_3_2": "06.集成战略/05.岁的界园志异/游览者列表/03.我见青山_Part II",
    "186.month_record_rogue_5_3_3": "06.集成战略/05.岁的界园志异/游览者列表/03.我见青山_Part III",
    "187.month_record_rogue_5_4_1": "06.集成战略/05.岁的界园志异/游览者列表/04.今朝醉_Part I",
    "188.month_record_rogue_5_4_2": "06.集成战略/05.岁的界园志异/游览者列表/04.今朝醉_Part II",
    "189.month_record_rogue_5_4_3": "06.集成战略/05.岁的界园志异/游览者列表/04.今朝醉_Part III",
    "190.month_record_rogue_5_5_1": "06.集成战略/05.岁的界园志异/游览者列表/05.塞下曲_Part I",
    "191.month_record_rogue_5_5_2": "06.集成战略/05.岁的界园志异/游览者列表/05.塞下曲_Part II",
    "192.month_record_rogue_5_5_3": "06.集成战略/05.岁的界园志异/游览者列表/05.塞下曲_Part III",
    "193.month_record_rogue_5_6_1": "06.集成战略/05.岁的界园志异/游览者列表/06.生生不息_Part I",
    "194.month_record_rogue_5_6_2": "06.集成战略/05.岁的界园志异/游览者列表/06.生生不息_Part II",
    "195.month_record_rogue_5_6_3": "06.集成战略/05.岁的界园志异/游览者列表/06.生生不息_Part III",
    "196.month_record_rogue_5_7_1": "06.集成战略/05.岁的界园志异/游览者列表/07.个中滋味_Part I",
    "197.month_record_rogue_5_7_2": "06.集成战略/05.岁的界园志异/游览者列表/07.个中滋味_Part II",
    "198.month_record_rogue_5_7_3": "06.集成战略/05.岁的界园志异/游览者列表/07.个中滋味_Part III",
    "199.month_record_rogue_5_8_1": "06.集成战略/05.岁的界园志异/游览者列表/08.见剑_Part I",
    "200.month_record_rogue_5_8_2": "06.集成战略/05.岁的界园志异/游览者列表/08.见剑_Part II",
    "201.month_record_rogue_5_8_3": "06.集成战略/05.岁的界园志异/游览者列表/08.见剑_Part III",
    # rogue_6 monthrecord (idx 211-216, 2 months × 3 parts)
    "214.month_record_rogue_6_1_1": "06.集成战略/06.沉沦者的黑流树海/实践者列表/01.无畏_Part I",
    "215.month_record_rogue_6_1_2": "06.集成战略/06.沉沦者的黑流树海/实践者列表/01.无畏_Part II",
    "216.month_record_rogue_6_1_3": "06.集成战略/06.沉沦者的黑流树海/实践者列表/01.无畏_Part III",
    "217.month_record_rogue_6_2_1": "06.集成战略/06.沉沦者的黑流树海/实践者列表/02.向前走？_Part I",
    "218.month_record_rogue_6_2_2": "06.集成战略/06.沉沦者的黑流树海/实践者列表/02.向前走？_Part II",
    "219.month_record_rogue_6_2_3": "06.集成战略/06.沉沦者的黑流树海/实践者列表/02.向前走？_Part III",
    "220.month_record_rogue_6_3_1": "06.集成战略/06.沉沦者的黑流树海/实践者列表/03.未冷的_Part I",
    "221.month_record_rogue_6_3_2": "06.集成战略/06.沉沦者的黑流树海/实践者列表/03.未冷的_Part II",
    "222.month_record_rogue_6_3_3": "06.集成战略/06.沉沦者的黑流树海/实践者列表/03.未冷的_Part III",
    "223.month_record_rogue_6_4_1": "06.集成战略/06.沉沦者的黑流树海/实践者列表/04.南方往事_Part I",
    "224.month_record_rogue_6_4_2": "06.集成战略/06.沉沦者的黑流树海/实践者列表/04.南方往事_Part II",
    "225.month_record_rogue_6_4_3": "06.集成战略/06.沉沦者的黑流树海/实践者列表/04.南方往事_Part III",
    "226.month_record_rogue_6_5_1": "06.集成战略/06.沉沦者的黑流树海/实践者列表/05.循光_Part I",
    "227.month_record_rogue_6_5_2": "06.集成战略/06.沉沦者的黑流树海/实践者列表/05.循光_Part II",
    "228.month_record_rogue_6_5_3": "06.集成战略/06.沉沦者的黑流树海/实践者列表/05.循光_Part III",
    "61.challenge_rogue_3_1_1": "06.集成战略/03.探索者的银凇止境/迷途所见/01.失败的科考记录",
    "62.challenge_rogue_3_1_10": "06.集成战略/03.探索者的银凇止境/迷途所见/10.未能融化的冰雪",
    "63.challenge_rogue_3_1_11": "06.集成战略/03.探索者的银凇止境/迷途所见/11.完全归纳推理",
    "64.challenge_rogue_3_1_12": "06.集成战略/03.探索者的银凇止境/迷途所见/12.无处可去的讯号",
    "65.challenge_rogue_3_1_13": "06.集成战略/03.探索者的银凇止境/迷途所见/13.远见终局",
    "66.challenge_rogue_3_1_2": "06.集成战略/03.探索者的银凇止境/迷途所见/02.求援信",
    "67.challenge_rogue_3_1_3": "06.集成战略/03.探索者的银凇止境/迷途所见/03.关于过去的预感",
    "68.challenge_rogue_3_1_4": "06.集成战略/03.探索者的银凇止境/迷途所见/04.兑现厄运",
    "69.challenge_rogue_3_1_5": "06.集成战略/03.探索者的银凇止境/迷途所见/05.倒序",
    "70.challenge_rogue_3_1_6": "06.集成战略/03.探索者的银凇止境/迷途所见/06.盲目的先知",
    "71.challenge_rogue_3_1_7": "06.集成战略/03.探索者的银凇止境/迷途所见/07.素未谋面的故人",
    "72.challenge_rogue_3_1_8": "06.集成战略/03.探索者的银凇止境/迷途所见/08.差错的起点",
    "73.challenge_rogue_3_1_9": "06.集成战略/03.探索者的银凇止境/迷途所见/09.滴水石穿",
    "25.endbook_rogue_2_1_1": "06.集成战略/02.水月与深蓝之树/刻时碑林/01.平凡即是喜乐_Part I",
    "26.endbook_rogue_2_1_2": "06.集成战略/02.水月与深蓝之树/刻时碑林/01.平凡即是喜乐_Part II",
    "27.endbook_rogue_2_1_3": "06.集成战略/02.水月与深蓝之树/刻时碑林/01.平凡即是喜乐_Part III",
    "28.endbook_rogue_2_2_1": "06.集成战略/02.水月与深蓝之树/刻时碑林/02.静谧时代_Part I",
    "29.endbook_rogue_2_2_2": "06.集成战略/02.水月与深蓝之树/刻时碑林/02.静谧时代_Part II",
    "30.endbook_rogue_2_2_3": "06.集成战略/02.水月与深蓝之树/刻时碑林/02.静谧时代_Part III",
    "31.endbook_rogue_2_3_1": "06.集成战略/02.水月与深蓝之树/刻时碑林/03.息潮的代价_Part I",
    "32.endbook_rogue_2_3_2": "06.集成战略/02.水月与深蓝之树/刻时碑林/03.息潮的代价_Part II",
    "33.endbook_rogue_2_3_3": "06.集成战略/02.水月与深蓝之树/刻时碑林/03.息潮的代价_Part III",
    "34.endbook_rogue_2_4_1": "06.集成战略/02.水月与深蓝之树/刻时碑林/04.如星空般深蓝_Part I",
    "35.endbook_rogue_2_4_2": "06.集成战略/02.水月与深蓝之树/刻时碑林/04.如星空般深蓝_Part II",
    "36.endbook_rogue_2_4_3": "06.集成战略/02.水月与深蓝之树/刻时碑林/04.如星空般深蓝_Part III",
    "74.endbook_rogue_3_1_1": "06.集成战略/03.探索者的银凇止境/边缘历史集/01.越过群山_Part I",
    "75.endbook_rogue_3_1_2": "06.集成战略/03.探索者的银凇止境/边缘历史集/01.越过群山_Part II",
    "76.endbook_rogue_3_1_3": "06.集成战略/03.探索者的银凇止境/边缘历史集/01.越过群山_Part III",
    "77.endbook_rogue_3_1_4": "06.集成战略/03.探索者的银凇止境/边缘历史集/01.越过群山_Part IV",
    "78.endbook_rogue_3_2_1": "06.集成战略/03.探索者的银凇止境/边缘历史集/02.直至冬夜降临_Part I",
    "79.endbook_rogue_3_2_2": "06.集成战略/03.探索者的银凇止境/边缘历史集/02.直至冬夜降临_Part II",
    "80.endbook_rogue_3_2_3": "06.集成战略/03.探索者的银凇止境/边缘历史集/02.直至冬夜降临_Part III",
    "81.endbook_rogue_3_2_4": "06.集成战略/03.探索者的银凇止境/边缘历史集/02.直至冬夜降临_Part IV",
    "82.endbook_rogue_3_3_1": "06.集成战略/03.探索者的银凇止境/边缘历史集/03.自深处的一瞥_Part I",
    "83.endbook_rogue_3_3_2": "06.集成战略/03.探索者的银凇止境/边缘历史集/03.自深处的一瞥_Part II",
    "84.endbook_rogue_3_3_3": "06.集成战略/03.探索者的银凇止境/边缘历史集/03.自深处的一瞥_Part III",
    "85.endbook_rogue_3_3_4": "06.集成战略/03.探索者的银凇止境/边缘历史集/03.自深处的一瞥_Part IV",
    "86.endbook_rogue_3_4_1": "06.集成战略/03.探索者的银凇止境/边缘历史集/04.终始_Part I",
    "87.endbook_rogue_3_4_2": "06.集成战略/03.探索者的银凇止境/边缘历史集/04.终始_Part II",
    "88.endbook_rogue_3_4_3": "06.集成战略/03.探索者的银凇止境/边缘历史集/04.终始_Part III",
    "89.endbook_rogue_3_4_4": "06.集成战略/03.探索者的银凇止境/边缘历史集/04.终始_Part IV",
    "114.endbook_rogue_4_1_1": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/01.憧憬未来_Part I",
    "115.endbook_rogue_4_1_2": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/01.憧憬未来_Part II",
    "116.endbook_rogue_4_1_3": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/01.憧憬未来_Part III",
    "117.endbook_rogue_4_1_4": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/01.憧憬未来_Part IV",
    "118.endbook_rogue_4_2_1": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/02.双王记_Part I",
    "119.endbook_rogue_4_2_2": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/02.双王记_Part II",
    "120.endbook_rogue_4_2_3": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/02.双王记_Part III",
    "121.endbook_rogue_4_2_4": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/02.双王记_Part IV",
    "122.endbook_rogue_4_3_1": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/03.天使之城_Part I",
    "123.endbook_rogue_4_3_2": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/03.天使之城_Part II",
    "124.endbook_rogue_4_3_3": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/03.天使之城_Part III",
    "125.endbook_rogue_4_3_4": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/03.天使之城_Part IV",
    "126.endbook_rogue_4_4_1": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/04.遁入阇那_Part I",
    "127.endbook_rogue_4_4_2": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/04.遁入阇那_Part II",
    "128.endbook_rogue_4_4_3": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/04.遁入阇那_Part III",
    "129.endbook_rogue_4_4_4": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/04.遁入阇那_Part IV",
    "130.endbook_rogue_4_5_1": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/05.无瑕之日_Part I",
    "131.endbook_rogue_4_5_2": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/05.无瑕之日_Part II",
    "132.endbook_rogue_4_5_3": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/05.无瑕之日_Part III",
    "133.endbook_rogue_4_5_4": "06.集成战略/04.萨卡兹的无终奇语/预言诗篇/05.无瑕之日_Part IV",
    "158.endbook_rogue_5_1_1": "06.集成战略/05.岁的界园志异/界园秘辛/01.依律镇抚_Part I",
    "159.endbook_rogue_5_1_2": "06.集成战略/05.岁的界园志异/界园秘辛/01.依律镇抚_Part II",
    "160.endbook_rogue_5_1_3": "06.集成战略/05.岁的界园志异/界园秘辛/01.依律镇抚_Part III",
    "161.endbook_rogue_5_1_4": "06.集成战略/05.岁的界园志异/界园秘辛/01.依律镇抚_Part IV",
    "162.endbook_rogue_5_2_1": "06.集成战略/05.岁的界园志异/界园秘辛/02.长卷留痕_Part I",
    "163.endbook_rogue_5_2_2": "06.集成战略/05.岁的界园志异/界园秘辛/02.长卷留痕_Part II",
    "164.endbook_rogue_5_2_3": "06.集成战略/05.岁的界园志异/界园秘辛/02.长卷留痕_Part III",
    "165.endbook_rogue_5_2_4": "06.集成战略/05.岁的界园志异/界园秘辛/02.长卷留痕_Part IV",
    "166.endbook_rogue_5_3_1": "06.集成战略/05.岁的界园志异/界园秘辛/03.黑白入玄_Part I",
    "167.endbook_rogue_5_3_2": "06.集成战略/05.岁的界园志异/界园秘辛/03.黑白入玄_Part II",
    "168.endbook_rogue_5_3_3": "06.集成战略/05.岁的界园志异/界园秘辛/03.黑白入玄_Part III",
    "169.endbook_rogue_5_3_4": "06.集成战略/05.岁的界园志异/界园秘辛/03.黑白入玄_Part IV",
    "170.endbook_rogue_5_4_1": "06.集成战略/05.岁的界园志异/界园秘辛/04.无中生有_Part I",
    "171.endbook_rogue_5_4_2": "06.集成战略/05.岁的界园志异/界园秘辛/04.无中生有_Part II",
    "172.endbook_rogue_5_4_3": "06.集成战略/05.岁的界园志异/界园秘辛/04.无中生有_Part III",
    "173.endbook_rogue_5_4_4": "06.集成战略/05.岁的界园志异/界园秘辛/04.无中生有_Part IV",
    "174.endbook_rogue_5_5_1": "06.集成战略/05.岁的界园志异/界园秘辛/05.落子无悔_Part I",
    "175.endbook_rogue_5_5_2": "06.集成战略/05.岁的界园志异/界园秘辛/05.落子无悔_Part II",
    "176.endbook_rogue_5_5_3": "06.集成战略/05.岁的界园志异/界园秘辛/05.落子无悔_Part III",
    "177.endbook_rogue_5_5_4": "06.集成战略/05.岁的界园志异/界园秘辛/05.落子无悔_Part IV",
    "202.endbook_rogue_6_1_1": "06.集成战略/06.沉沦者的黑流树海/分形索引/01.强制重启_Part I",
    "203.endbook_rogue_6_1_2": "06.集成战略/06.沉沦者的黑流树海/分形索引/01.强制重启_Part II",
    "204.endbook_rogue_6_1_3": "06.集成战略/06.沉沦者的黑流树海/分形索引/01.强制重启_Part III",
    "205.endbook_rogue_6_2_1": "06.集成战略/06.沉沦者的黑流树海/分形索引/02.维度重构_Part I",
    "206.endbook_rogue_6_2_2": "06.集成战略/06.沉沦者的黑流树海/分形索引/02.维度重构_Part II",
    "207.endbook_rogue_6_2_3": "06.集成战略/06.沉沦者的黑流树海/分形索引/02.维度重构_Part III",
    "208.endbook_rogue_6_3_1": "06.集成战略/06.沉沦者的黑流树海/分形索引/03.纠缠，调和_Part I",
    "209.endbook_rogue_6_3_2": "06.集成战略/06.沉沦者的黑流树海/分形索引/03.纠缠，调和_Part II",
    "210.endbook_rogue_6_3_3": "06.集成战略/06.沉沦者的黑流树海/分形索引/03.纠缠，调和_Part III",
    "211.endbook_rogue_6_4_1": "06.集成战略/06.沉沦者的黑流树海/分形索引/04.旧日重燃_Part I",
    "212.endbook_rogue_6_4_2": "06.集成战略/06.沉沦者的黑流树海/分形索引/04.旧日重燃_Part II",
    "213.endbook_rogue_6_4_3": "06.集成战略/06.沉沦者的黑流树海/分形索引/04.旧日重燃_Part III",
    # obt/record (idx 1-35, 8+9+9+9 files for main_10-13 supplementary notes)
    "01.text_main_10_note_1": "08.主线补充/01.未署名的笔记本/几页笔记(1)",
    "02.text_main_10_note_2": "08.主线补充/01.未署名的笔记本/几页笔记(2)",
    "03.text_main_10_note_3": "08.主线补充/01.未署名的笔记本/几页笔记(3)",
    "04.text_main_10_note_4": "08.主线补充/01.未署名的笔记本/几页笔记(4)",
    "05.text_main_10_note_5": "08.主线补充/01.未署名的笔记本/几页笔记(5)",
    "06.text_main_10_note_6": "08.主线补充/01.未署名的笔记本/几页笔记(6)",
    "07.text_main_10_note_7": "08.主线补充/01.未署名的笔记本/几页笔记(7)",
    "08.text_main_10_note_8": "08.主线补充/01.未署名的笔记本/几页笔记(8)",
    "09.text_main_11_note_1": "08.主线补充/02.塔楼骑士之书/骑士生平(1)",
    "10.text_main_11_note_2": "08.主线补充/02.塔楼骑士之书/骑士生平(2)",
    "11.text_main_11_note_3": "08.主线补充/02.塔楼骑士之书/骑士生平(3)",
    "12.text_main_11_note_4": "08.主线补充/02.塔楼骑士之书/骑士生平(4)",
    "13.text_main_11_note_5": "08.主线补充/02.塔楼骑士之书/骑士生平(5)",
    "14.text_main_11_note_6": "08.主线补充/02.塔楼骑士之书/骑士生平(6)",
    "15.text_main_11_note_7": "08.主线补充/02.塔楼骑士之书/骑士生平(7)",
    "16.text_main_11_note_8": "08.主线补充/02.塔楼骑士之书/骑士生平(8)",
    "17.text_main_11_note_9": "08.主线补充/02.塔楼骑士之书/骑士生平(9)",
    "18.text_main_12_note_1": "08.主线补充/03.清理人的收藏/藏品记录(1)",
    "19.text_main_12_note_2": "08.主线补充/03.清理人的收藏/藏品记录(2)",
    "20.text_main_12_note_3": "08.主线补充/03.清理人的收藏/藏品记录(3)",
    "21.text_main_12_note_4": "08.主线补充/03.清理人的收藏/藏品记录(4)",
    "22.text_main_12_note_5": "08.主线补充/03.清理人的收藏/藏品记录(5)",
    "23.text_main_12_note_6": "08.主线补充/03.清理人的收藏/藏品记录(6)",
    "24.text_main_12_note_7": "08.主线补充/03.清理人的收藏/藏品记录(7)",
    "25.text_main_12_note_8": "08.主线补充/03.清理人的收藏/藏品记录(8)",
    "26.text_main_12_note_9": "08.主线补充/03.清理人的收藏/藏品记录(9)",
    "27.text_main_13_note_1": "08.主线补充/04.温德米尔的快乐之家/明信片内容(1)",
    "28.text_main_13_note_2": "08.主线补充/04.温德米尔的快乐之家/明信片内容(2)",
    "29.text_main_13_note_3": "08.主线补充/04.温德米尔的快乐之家/明信片内容(3)",
    "30.text_main_13_note_4": "08.主线补充/04.温德米尔的快乐之家/明信片内容(4)",
    "31.text_main_13_note_5": "08.主线补充/04.温德米尔的快乐之家/明信片内容(5)",
    "32.text_main_13_note_6": "08.主线补充/04.温德米尔的快乐之家/明信片内容(6)",
    "33.text_main_13_note_7": "08.主线补充/04.温德米尔的快乐之家/明信片内容(7)",
    "34.text_main_13_note_8": "08.主线补充/04.温德米尔的快乐之家/明信片内容(8)",
    "35.text_main_13_note_9": "08.主线补充/04.温德米尔的快乐之家/明信片内容(9)",
}


# Mapping: zone_id → (chapter_subdir_name, materials_filename) for obt/record supplementary materials.
# These texts come from zone_table.json's zoneRecordGroupedData (TOUGH rewards' textDesc).
RECORD_MATERIALS = {
    "main_10": ("01.未署名的笔记本", "零散剪贴"),
    "main_11": ("02.塔楼骑士之书", "实物资料"),
    "main_12": ("03.清理人的收藏", "藏品来源"),
    "main_13": ("04.温德米尔的快乐之家", "其后的记录"),
}


def _write_record_materials(story_dir: Path, base_cov_dir: Path) -> int:
    """Write supplementary 实物资料 files for obt/record main chapters.

    Each chapter's notes carry short ``textDesc`` blurbs on their TOUGH-difficulty
    reward entries in zone_table.json. These are aggregated into one file per
    chapter (e.g. ``08.主线补充/01.未署名的笔记本/零散剪贴.txt``).
    """
    zone_path = story_dir.parent / "excel" / "zone_table.json"
    if not zone_path.exists():
        return 0
    try:
        zone_tbl = json.loads(zone_path.read_text("utf-8"))
    except (json.JSONDecodeError, OSError):
        return 0
    grouped = zone_tbl.get("zoneRecordGroupedData") or {}

    written = 0
    for zone_id, (chapter_dir_name, materials_name) in RECORD_MATERIALS.items():
        zdata = grouped.get(zone_id)
        if not isinstance(zdata, dict):
            continue
        records = zdata.get("records") or []
        if not isinstance(records, list) or not records:
            continue

        # Each note contributes at most one non-empty textDesc (typically on the
        # TOUGH reward entry); collect those that exist.
        descs: list[str] = []
        for rec in records:
            if not isinstance(rec, dict):
                continue
            for r in rec.get("rewards") or []:
                if not isinstance(r, dict):
                    continue
                td = (r.get("textDesc") or "").strip()
                if td:
                    descs.append(td)
                    break

        if not descs:
            continue

        chapter_dir = base_cov_dir / chapter_dir_name
        chapter_dir.mkdir(parents=True, exist_ok=True)
        parts = [f"\r\n\r\n{materials_name}({i})\r\n\r\n{td}\r\n"
                 for i, td in enumerate(descs, 1)]
        content = crlf("".join(parts))
        (chapter_dir / f"{materials_name}.txt").write_text(content, "utf-8", newline="")
        written += 1
    return written


def _load_challenge_des(story_dir: Path) -> dict[tuple[str, int], str]:
    """Load roguelike challenge descriptions keyed by (season, challenge_num)."""
    result: dict[tuple[str, int], str] = {}
    topic_path = story_dir.parent / "excel" / "roguelike_topic_table.json"
    if not topic_path.exists():
        return result
    try:
        topic_tbl = json.loads(topic_path.read_text("utf-8"))
    except (json.JSONDecodeError, OSError):
        return result
    for season, sdata in (topic_tbl.get("details") or {}).items():
        if not isinstance(sdata, dict):
            continue
        challenges = sdata.get("challenges") or {}
        if not isinstance(challenges, dict):
            continue
        for ch_key, ch_data in challenges.items():
            if not isinstance(ch_data, dict):
                continue
            m = re.match(rf"^{re.escape(season)}_challenge_(\d+)$", ch_key)
            if not m:
                continue
            des = ch_data.get("challengeDes", "")
            if des:
                result[(season, int(m.group(1)))] = des
    return result


# Match challenge scene names like "challenge_rogue_3_1_5" → season=3, num=5
_CHALLENGE_RE = re.compile(r"^challenge_rogue_(\d+)_\d+_(\d+)$")


def extract_special_obt(story_dir: Path, overview_dir: Path, collected_dir: Path) -> None:
    """Extract special content from obt/ subdirectories."""
    obt = story_dir / "obt"
    if not obt.exists():
        return

    challenge_des = _load_challenge_des(story_dir)
    special_count = 0
    collected_entries: list[tuple[str, list[str], str | None]] = []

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
        col_path = col_dir / f"{safe_name(dir_name)}.txt"
        cov_dir.mkdir(parents=True, exist_ok=True)
        col_dir.mkdir(parents=True, exist_ok=True)
        is_roguelike = subdir in ("rogue", "roguelike")

        def _append_collected(title: str, dl: list[str], mapped_value: str | None = None) -> None:
            # Determine which collected file to write to
            cur_col_path = col_path
            col_title = dir_name
            if is_roguelike and mapped_value and "/" in mapped_value:
                parts = mapped_value.split("/")
                # parts = ["06.集成战略", "01.傀影与猩红孤钻", ...]
                if len(parts) >= 2 and parts[1]:
                    season = parts[1]
                    # Remove NN. prefix from season folder name
                    if "." in season:
                        season = season.split(".", 1)[1]
                    cur_col_path = col_dir / f"{parts[0]}_{safe_name(season)}.txt"
                    col_title = f"{parts[0]}_{season}"
            if cur_col_path.exists():
                existing = cur_col_path.read_text("utf-8", errors="replace")
                append_text = f"\r\n\r\n{title}\r\n\r\n" + "\r\n".join(dl) + "\r\n"
                cur_col_path.write_text(existing.rstrip("\r\n") + append_text, "utf-8", newline="")
            else:
                content = crlf(f"《{col_title}》\r\n\r\n{title}\r\n\r\n" + "\r\n".join(dl) + "\r\n")
                cur_col_path.write_text(content, "utf-8", newline="")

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
                continue
            file_cov_dir.mkdir(parents=True, exist_ok=True)
            content = fpath.read_text("utf-8", errors="replace")
            dialog = parse_dialog(content)
            if not dialog:
                continue
            # Inject challengeDes as the first line for roguelike challenge scenes
            m_ch = _CHALLENGE_RE.match(scene_name)
            if m_ch:
                des = challenge_des.get((f"rogue_{m_ch.group(1)}", int(m_ch.group(2))))
                if des:
                    dialog.insert(0, des)
            scene_text = crlf(f"{safe_title}\r\n\r\n" + "\r\n".join(dialog) + "\r\n")
            (file_cov_dir / f"{safe_name(safe_title)}.txt").write_text(scene_text, "utf-8", newline="")

            # Handle duplicate mappings: same source → multiple output names
            base_stem = scene_name
            appended = False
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
                    alt_text = crlf(f"{alt_title}\r\n\r\n" + "\r\n".join(dialog) + "\r\n")
                    (alt_cov_dir / f"{safe_name(alt_title)}.txt").write_text(alt_text, "utf-8", newline="")
                    special_count += 1
                    collected_entries.append((alt_title, dialog, alt_mapped))
                    appended = True
            if not appended:
                collected_entries.append((safe_title, dialog, mapped))
            special_count += 1

        def _collected_sort_key(entry):
            title, dialog, mapped = entry
            m = re.match(r"^(\d+)\.", title)
            num = int(m.group(1)) if m else 0

            # Extract content-type folder from mapped value, e.g.
            # "06.集成战略/01.傀影与猩红孤钻/月度小队/01.卡兹戴尔联谊会_Part I"
            folder = ""
            if mapped:
                parts = mapped.split("/")
                if len(parts) >= 3:
                    folder = parts[2]

            if title.startswith("00."):
                group = 0  # 序章
            elif not folder:
                group = 1  # 结局/普通场景
            elif folder in ("刻时碑林", "边缘历史集", "预言诗篇", "界园秘辛", "分形索引"):
                group = 2  # endbook
            elif folder in ("月度小队", "追忆映射", "探索者档案", "讲述者列表", "游览者列表", "实践者列表"):
                group = 3  # monthrecord
            elif folder == "迷途所见":
                group = 4  # challenge
            else:
                group = 1

            return (group, num, title)

        collected_entries.sort(key=_collected_sort_key)
        for title, dialog, mapped_value in collected_entries:
            _append_collected(title, dialog, mapped_value)
        collected_entries.clear()

        # Roguelike seasons use per-season collected files; remove any
        # leftover big combined file (e.g., 06.集成战略.txt) if it exists.
        if is_roguelike and col_path.exists():
            try:
                col_path.unlink()
            except OSError:
                pass

        # Special: write supplementary 实物资料 files for obt/record chapters
        if subdir == "record":
            special_count += _write_record_materials(story_dir, cov_dir)

    # Remove empty fallback directories (also for sandboxperm)
    _fallback_names = ["其他", "其他对话", "月度记录", "挑战", "编录"]
    for subdir_name in special_dirs:
        src = obt / subdir_name
        if not src.exists():
            continue
        # Find corresponding output dir
        prefix = special_dirs[subdir_name][1]
        if prefix:
            dir_name = f"{prefix}.{special_dirs[subdir_name][0]}"
        else:
            dir_name = special_dirs[subdir_name][0]
        cov_dir = overview_dir / "特殊" / dir_name
        if cov_dir.exists():
            # Remove empty fallback subdirs
            for fallback in _fallback_names:
                fb = cov_dir / fallback
                if fb.exists():
                    try:
                        if not any(fb.iterdir()):
                            fb.rmdir()
                    except OSError:
                        pass

    if special_count > 0:
        print(f"    特殊(obt): {special_count} scenes")
