"""ark_story configuration — all paths in one place.

DATA_DIR 默认指向项目同级目录 ark-unpack/ArknightsGamedata（解包管线产出，
含从社区继承的历史剧情数据），OUTPUT_DIR 默认为项目根下的 output/；
均可用命令行 --data/--output 覆盖。
"""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent

DATA_DIR = PROJECT_ROOT.parent / "ark-unpack" / "ArknightsGamedata"
OUTPUT_DIR = PROJECT_ROOT / "output"
