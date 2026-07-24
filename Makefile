# ArkStory — Makefile for story extraction pipeline
# Usage: make extract   (run once)   |   make setup   (first time)

DATA_DIR  ?= upstream/ArknightsGameData/zh_CN/gamedata
OUTPUT_DIR ?= output
SCRIPT    ?= ../arkdps-des/scripts/extract_story.py

.PHONY: setup extract clean

setup:
	@echo "=== Cloning upstream ArknightsGameData ==="
	git submodule add https://github.com/yuanyan3060/ArknightsGameData.git upstream/ArknightsGameData || true
	git submodule update --init --recursive

extract:
	@echo "=== Extracting stories ==="
	python3 $(SCRIPT) --data $(DATA_DIR) --output $(OUTPUT_DIR)
	@echo "Done: $(OUTPUT_DIR)"

clean:
	rm -rf $(OUTPUT_DIR)
