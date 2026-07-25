# ark_story — 明日方舟剧情文本提取

从 Arknights 游戏解包数据中提取全部剧情文本，按「剧情一览」结构输出为可阅读的 .txt 文件，并生成按章节合并的「合集版」。

## 上游数据来源

需要 Arknights 游戏解包数据（如 [ArknightsGameData](https://github.com/yuanyan3060/ArknightsGameData) 或本地解包）：

```
gamedata/
├── excel/                          # 元数据 JSON
│   ├── story_review_table.json     # 场景名称/排序/路径
│   ├── zone_table.json             # 章节名称 + 主线补充实物文本
│   ├── roguelike_topic_table.json  # 集成战略挑战描述/月度小队名称
│   ├── handbook_info_table.json    # 干员档案
│   └── battle_equip_table.json     # 模组文本
├── character_table.json            # 干员名称
├── charword_table.json             # 干员语音
└── story/                          # 剧情文本 DSL
    ├── obt/                        # 主线/集成战略/生息演算/危机合约
    └── activities/                 # 支线/故事集/愚人节
```

## 输出结构

```
output/
├── 剧情一览/
│   ├── 主线/           # 18 章
│   ├── 支线/           # 52 章
│   ├── 故事集/         # 21 章
│   ├── 干员密录/       # 377 密录
│   ├── 特殊/
│   │   ├── 00.四月辑录/
│   │   ├── 01.危机合约/
│   │   ├── 02.荷谟伊智境/
│   │   ├── 03.多维合作/  04.保全派驻/  05.卫戍协议/
│   │   ├── 06.集成战略/  (7 季 + 编录/月度记录/挑战)
│   │   ├── 07.生息演算/  (2 季)
│   │   └── 08.主线补充/  (4 章笔记+实物资料)
│   └── 干员档案/       # 433 干员
└── 合集版/              # 按章节合并
```

## 对话解析

剧情文本 DSL 中的指令处理：

| DSL 格式 | 输出 |
|---------|------|
| `[name="speaker"] text` | `"speaker": text` |
| `[Dialog(head="char_id")] text` | `"char_id": text` |
| `[Decision(options="A;B", values="1;2")]` | 选项/分支结构 |
| `[Blocker(block=true, fadetime≥0.5)]` | (灰幕) |
| `[Title]` / `[Div]` | 跳过 |

## 特殊处理

- **集成战略**：7 季内容从 `obt/roguelike/ro1~ro6` 和 `obt/rogue/` 提取，按季节分目录，含关卡剧情、编录（刻时碑林/边缘历史集等）、阅读记录（月度小队/追忆映射等）、挑战（迷途所见）
- **挑战描述**：从 `roguelike_topic_table.json` 注入每个挑战文件首行
- **月度小队名称**：从 `roguelike_topic_table.json` 的 `monthSquad.teamName` 读取
- **愚人节/荷谟伊/危机合约**：活动目录不在 `story_review_table` 中，单独映射
- **主线补充**：笔记文本来自 `obt/record/`，实物文本来自 `zone_table.json`
- **生息演算**：战斗指引（`tr_*`、`dialog_*`）不提取
- **排序**：「合集版」由 `scripts/collect.py` 从「剧情一览」目录结构打包生成，秩序由目录结构保证

## 使用方法

```bash
# 默认路径（见 config.py）
python extract_story.py

# 指定路径
python extract_story.py --data /path/to/gamedata --output /path/to/output

# 仅生成合集版（已有剧情一览时）
python scripts/collect.py --overview output/剧情一览 --output output/合集版
```

路径默认值在 `config.py` 中配置。

## 许可

MIT
