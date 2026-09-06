"""Dialog parser and small path/name helpers for story extraction."""
from __future__ import annotations

import re
from pathlib import Path


def parse_dialog(content: str) -> list[str]:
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

            # Alternate dialog format: [Dialog(head="char_id", delay=N)]text
            m_dialog_head = re.match(r'\[Dialog\(head="([^"]*)".*\)\]\s*(.*)', line)
            if m_dialog_head:
                current_name = m_dialog_head.group(1)
                text = m_dialog_head.group(2).strip()
                if text:
                    name_display = current_name if current_name else ""
                    lines.append(f'"{name_display}": {text}')
                continue

            # Skip [Title] and [Div] markers
            if line.startswith("[Title]") or line.startswith("[Div]"):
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


def crlf(text: str) -> str:
    """Ensure CRLF line endings."""
    return text.replace("\r\n", "\n").replace("\n", "\r\n")


def find_story_file(story_dir: Path, story_txt: str) -> Path | None:
    """Find a story .txt file by its storyTxt path."""
    for prefix in ["", "obt/", "activities/"]:
        candidate = story_dir / prefix / f"{story_txt}.txt"
        if candidate.exists():
            return candidate
    return None


def safe_name(name: str) -> str:
    """Make a filename-safe string."""
    for ch in '/\\:*?"<>|':
        name = name.replace(ch, "_")
    return name
