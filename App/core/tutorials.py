from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from . import config, models, paths, storage

README_NAMES = [
    "readme.md", "readme.txt", "readme", "使用说明.txt", "使用教程.txt",
    "说明.txt", "readme.markdown", "readme.mdown", "usage.txt",
]


def all_items() -> dict[str, dict[str, Any]]:
    return config.load_tutorials()


def get(tool_id: str) -> dict[str, Any]:
    items = all_items()
    return models.normalize_tutorial(items.get(tool_id) or {})


def save(tool_id: str, data: dict[str, Any]) -> dict[str, Any]:
    items = all_items()
    tutorial = models.normalize_tutorial(data)
    tutorial["updated_at"] = models.now_iso()
    items[tool_id] = tutorial
    config.save_tutorials(items)
    return tutorial


def delete(tool_id: str) -> None:
    items = all_items()
    if tool_id in items:
        items.pop(tool_id, None)
        config.save_tutorials(items)


def meta(tool_id: str) -> dict[str, Any]:
    tutorial = get(tool_id)
    return {
        "summary": tutorial.get("summary") or "",
        "command_count": len(tutorial.get("commands") or []),
        "has_content": bool(tutorial.get("content") or tutorial.get("commands")),
    }


def template(tool: dict[str, Any]) -> str:
    name = tool.get("name") or "工具"
    desc = tool.get("description") or ""
    return (
        f"# {name}\n\n"
        f"## 简介\n{desc or '在这里补充这个工具的用途和适用场景。'}\n\n"
        "## 常用命令\n\n```text\n# 在这里写命令示例\n```\n\n"
        "## 参数说明\n\n- 参数：说明\n\n"
        "## 注意事项\n\n"
        "- 请仅在获得授权的环境中使用。\n"
        "- 命令示例请按实际版本调整。\n"
    )


def _find_readme(tool_path: Path) -> Path | None:
    folder = tool_path if tool_path.is_dir() else tool_path.parent
    for base in (folder, folder.parent):
        for name in README_NAMES:
            p = base / name
            if p.is_file():
                return p
    for root, dirs, files in os.walk(folder.parent if folder.parent.exists() else folder):
        depth = len(Path(root).parts) - len(folder.parts)
        if depth > 2:
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if d.lower() not in {"__pycache__", "node_modules", ".git", "jre", "jdk", "python", "python3"}]
        for name in README_NAMES:
            p = Path(root) / name
            if p.is_file():
                return p
    return None


def extract_commands(text: str, stem: str) -> list[dict[str, Any]]:
    if not text:
        return []
    lines: list[str] = []
    for block in re.findall(r"```[^\n]*\n(.*?)```", text, re.S):
        for raw in block.splitlines():
            line = raw.strip()
            if line and not line.startswith("#"):
                lines.append(line)
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", "!", "[", "|", ">")):
            continue
        low = line.lower()
        if low.startswith(("python ", "python3 ", "py ", "java ", "java -jar", "./")) or stem.lower() in low:
            lines.append(line)
    out: list[dict[str, Any]] = []
    seen = set()
    for line in lines:
        line = line.strip().lstrip("$").strip().lstrip(">").strip()
        if len(line) < 3 or len(line) > 500 or line in seen:
            continue
        if not re.search(r"(\s-{1,2}[A-Za-z]|\.py\b|\.jar\b|\.exe\b)", line):
            continue
        seen.add(line)
        out.append({
            "label": f"README 示例 {len(out) + 1}",
            "command": line,
            "note": "来自工具目录 README，请按实际版本调整",
            "kind": "full",
            "source": "readme",
        })
        if len(out) >= 4:
            break
    return out


def import_readme(tool: dict[str, Any]) -> dict[str, Any]:
    tool_path = paths.resolve_path(tool.get("path") or "")
    if not tool_path:
        raise FileNotFoundError("工具路径为空")
    readme = _find_readme(tool_path)
    if not readme:
        raise FileNotFoundError("工具目录中没有找到 README/使用说明")
    text = storage.read_text(readme)
    tutorial = get(tool["id"])
    commands = extract_commands(text, tool_path.stem)
    if not tutorial.get("commands"):
        tutorial["commands"] = commands
    tutorial["content"] = text[:200000]
    tutorial["source"] = "readme"
    tutorial["updated_at"] = models.now_iso()
    items = all_items()
    items[tool["id"]] = tutorial
    config.save_tutorials(items)
    return {"tutorial": tutorial, "readme": str(readme), "commands_found": len(commands)}
