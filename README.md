# Arknights Story Extraction

从 ArknightsGameData 提取全部剧情文本，生成三种格式的阅读友好输出。

## 使用

```bash
python scripts/extract_story.py --data /path/to/gamedata --output /path/to/output
```

数据目录需包含 `excel/` 和 `story/` 子目录（即解包后的 ArknightsGameData 根目录）。

## 输出结构

```
output/
├── 剧情一览/              # 逐场景独立文件
│   ├── 主线/              #   00-17 章，按章节子目录
│   ├── 支线/              #   01-52，编号前缀
│   ├── 故事集/            #   01-21，编号前缀
│   ├── 特殊/              #   危机合约、集成战略、生息演算
│   ├── 干员密录/          #   角色名_故事名.txt（扁平）
│   └── 干员档案/          #   433 名干员完整档案（扁平）
└── 合集版/                # 每章/每干员一个文件
    ├── 主线/ 支线/ 故事集/ 特殊/
    └── 干员/              #   档案 + 密录合并
```

## 上游数据依赖

| 输出板块 | 上游文件 | 关键字段 |
|---------|---------|---------|
| 场景索引 | `excel/story_review_table.json` | storyName, storyTxt, entryType, actType |
| 章节名 | `excel/zone_table.json` | zoneNameTitleCurrent, zoneNameSecond |
| 1.人员档案 | `excel/handbook_info_table.json` | storyTextAudio, patchIdList |
| 2.相关道具 | `excel/character_table.json` | itemUsage, itemDesc |
| 3.模组故事 | `excel/uniequip_table.json` → equipDict | uniEquipName, uniEquipDesc |
| 5.干员语音 | `excel/charword_table.json` → charWords | charId, voiceTitle, voiceText (CN) |
| 剧情对话 | `story/obt/main/*.txt`, `story/activities/**/*.txt` | DSL 格式 |
| 特殊内容 | `story/obt/rogue/`, `roguelike/`, `rune/`, `sandboxperm/` | 不在 review_table |
| 活动隐藏场景 | `story/activities/*/hidden_st*.txt` | HEADER 标签提取标题 |

## 分类规则

| entryType / actType | 分类 |
|--------------------|------|
| MAINLINE / MAIN_STORY | 主线 |
| ACTIVITY / ACTIVITY_STORY | 支线（01-52 编号） |
| MINI_ACTIVITY / MINI_STORY | 故事集（01-21 编号） |
| NONE/NONE + story_*_set_* | 干员密录 |
| obt/rogue/roguelike/rune/sandboxperm | 特殊 |

## 特判处理

### 阿米娅异格

- 档案拆自 `stories[].patchIdList`：`char_1001_amiya2`（近卫）、`char_1037_amiya3`（医疗）
- 职业硬编码映射（不在 character_table 中）
- 语音按标题变体拆分（36 标题 × 3 变体 → 术师/近卫/医疗）

### 主线第 15-17 章

`zone_table.zones` 仅含 main_0~14，ch15-17 从 `story_review_table` 的 MAINLINE 条目补充。

### 特殊内容场景名

集成战略、危机合约、生息演算的结局场景通过内容相似度匹配 sample 中的命名（31 条硬编码映射）。

### 活动隐藏场景

`activities/*/hidden_st*.txt` 不在 review_table 中，以 `NN.SP_标题` 格式追加到对应支线章节末尾。

### 同名关卡去重

同一章节内同名场景自动追加 (上)/(下) 后缀。

## 对话解析

Upstream DSL → Output format:

```
[name="speaker"] text    →  "speaker": text
[Decision(options="...")]  →  选项：分支N：
[Blocker(block=true, fadetime≥0.5)] → (灰幕)
其余舞台指令跳过
```

## 依赖

- Python 3.11+，纯标准库（零 pip 依赖）
- 可选：`pypinyin`（非必需，已扁平化目录结构）

## 许可

MIT License

本脚本仅提取和格式化上游游戏数据。输出文本版权归 Hypergryph / 鹰角网络所有。
# test workflow
