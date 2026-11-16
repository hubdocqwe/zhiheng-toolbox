from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from . import models, paths, storage
from .curated_docs import DOCS, build_markdown
from .jarinfo import inspect_jar

GROUPS: dict[str, str] = {
    "webshell": "WebShell 管理",
    "scan": "信息收集与扫描",
    "proxy": "抓包与代理",
    "exploit": "漏洞利用",
    "ops": "数据库与运维",
    "other": "其他工具",
}

CURATED: dict[str, dict[str, Any]] = {
    "AntSword": {
        "name": "中国蚁剑",
        "rel": "AntSword-Loader-v4.0.3-win32-x64/AntSword.exe",
        "type": "exe", "run_mode": "gui", "runtime": "",
        "description": "开源的跨平台 WebShell 管理工具",
        "readme_rel": "antSword-2.1.15/README_CN.md",
        "selected": True,
        "content": "启动后通过加载器打开蚁剑主程序；首次使用请按工具内提示配置编码器和 Shell。",
    },
    "Behinder": {
        "name": "冰蝎",
        "rel": "Behinder.jar",
        "type": "jar", "run_mode": "gui", "runtime": "java8",
        "description": "动态二进制加密的 WebShell 管理工具",
        "selected": True,
        "content": "启动后添加 Shell，选择对应服务端类型与加密器。",
    },
    "BurpSuite_Pro_V2026.6": {
        "name": "Burp Suite Pro 2026.6",
        "rel": "burpsuite_pro.jar",
        "type": "jar", "run_mode": "gui", "runtime": "java21",
        "description": "Web 渗透测试与抓包代理平台（中文加载版）",
        "jvm_args": (
            "-XX:+UseG1GC -XX:+UseStringDeduplication -XX:MaxGCPauseMillis=200 "
            "-XX:+IgnoreUnrecognizedVMOptions -XX:MaxRAMPercentage=50 "
            "-javaagent:BurpKeygenCN.jar=hanzify "
            "--add-opens=java.desktop/javax.swing=ALL-UNNAMED "
            "--add-opens=java.base/java.lang=ALL-UNNAMED "
            "--add-opens=java.base/jdk.internal.org.objectweb.asm=ALL-UNNAMED "
            "--add-opens=java.base/jdk.internal.org.objectweb.asm.tree=ALL-UNNAMED "
            "--add-opens=java.base/jdk.internal.org.objectweb.asm.Opcodes=ALL-UNNAMED "
            "--enable-native-access=ALL-UNNAMED -noverify"
        ),
        "selected": True,
        "content": "启动时会加载同目录的 BurpKeygenCN.jar 中文语言包。浏览器代理默认配置为 127.0.0.1:8080，按需修改。",
    },
    "clash": {
        "name": "Clash Verge",
        "rel": "clash-verge.exe",
        "type": "exe", "run_mode": "gui", "runtime": "",
        "description": "代理客户端与规则管理",
        "selected": True,
        "content": "启动后在界面中导入订阅或配置文件，再开启系统代理。",
    },
    "Cobalt_Strike_4.7": {
        "name": "Cobalt Strike 4.7",
        "rel": "Cobalt_Strike_CN.bat",
        "type": "bat", "run_mode": "console", "runtime": "java11",
        "description": "红队协作与后渗透平台（客户端，bat 启动）",
        "selected": True,
        "content": "这是客户端启动脚本，需要连接你自己的 Team Server。请仅在授权环境中使用。",
    },
    "7-ZipPortable": {
        "name": "7-Zip",
        "rel": "App/7-Zip64/7zFM.exe",
        "type": "exe", "run_mode": "gui", "runtime": "",
        "description": "压缩解压工具",
        "selected": True,
        "content": "打开后选择要压缩或解压的文件。",
    },
    "Dism++": {
        "name": "Dism++",
        "rel": "Dism++x64.exe",
        "type": "exe", "run_mode": "gui", "runtime": "",
        "description": "Windows 系统维护与清理工具",
        "selected": False,
        "content": "用于系统映像维护、清理与优化，按需使用。",
    },
    "d_safe_2.1.7.5": {
        "name": "D-Safe 2.1.7.5",
        "rel": "D_Safe_Manage.exe",
        "type": "exe", "run_mode": "gui", "runtime": "",
        "description": "D-Safe 管理端",
        "selected": True,
        "content": "启动后按工具内提示配置目标与参数。",
    },
    "dddd": {
        "name": "dddd",
        "rel": "dddd-next.exe",
        "type": "exe", "run_mode": "gui", "runtime": "",
        "description": "dddd（二开版）漏洞扫描与利用工具",
        "selected": True,
        "content": "启动后按工具内提示填写目标与扫描参数。",
    },
    "dirsearch": {
        "name": "dirsearch",
        "rel": "dirsearch.py",
        "type": "py", "run_mode": "console", "runtime": "python",
        "description": "目录扫描与 403 绕过工具",
        "readme_rel": "README.md",
        "selected": True,
        "commands": [
            {"label": "目录扫描 + 403 绕过", "command": '-u "http://<target>/" -b yes', "note": "替换 <target> 为授权目标", "kind": "params"},
            {"label": "目录扫描 + JS 提取", "command": '-u "http://<target>/" -j yes', "note": "替换 <target> 为授权目标", "kind": "params"},
            {"label": "扫描 + 指纹识别", "command": '-u "http://<target>/" -z yes', "note": "替换 <target> 为授权目标", "kind": "params"},
        ],
        "content": "默认不启用 jsfind 和 403bypass；参数示例见命令页签，请按实际版本调整。",
    },
    "finalshell": {
        "name": "FinalShell",
        "rel": "finalshell.exe",
        "type": "exe", "run_mode": "gui", "runtime": "",
        "description": "SSH / 服务器管理客户端",
        "selected": True,
        "content": "启动后新建 SSH 连接；如提示缺少 Java 环境，可在工具目录查看 download_jre.bat。",
    },
    "fscan": {
        "name": "fscan",
        "rel": "fscan.exe",
        "type": "exe", "run_mode": "console", "runtime": "",
        "description": "内网综合扫描工具",
        "selected": True,
        "commands": [
            {"label": "快速扫描", "command": "-h <target>", "note": "替换 <target> 为目标 IP 或域名", "kind": "params"},
            {"label": "网段扫描并保存", "command": "-h <target>/24 -o result.txt", "note": "替换 <target> 为授权网段", "kind": "params"},
            {"label": "指定端口", "command": "-h <target> -p 80,443,8080", "note": "替换 <target> 为目标 IP", "kind": "params"},
        ],
        "content": "命令行工具，建议在授权范围内使用。更多参数可在启动后执行 `fscan.exe -h` 查看。",
    },
    "Godzilla": {
        "name": "哥斯拉",
        "rel": "godzilla.jar",
        "type": "jar", "run_mode": "gui", "runtime": "java8",
        "description": "WebShell 管理工具",
        "selected": True,
        "content": "启动后添加 Shell，选择对应服务端类型与加密器。",
    },
    "LiqunKit_1.5.1": {
        "name": "LiqunKit 1.6.2",
        "rel": "LiqunKit_1.6.2_交流版.jar",
        "type": "jar", "run_mode": "gui", "runtime": "java8",
        "description": "LiqunKit 漏洞利用工具箱",
        "selected": True,
        "content": "启动后按工具内提示选择目标和利用模块；请仅在授权环境中使用。",
    },
    "mitan": {
        "name": "mitan",
        "rel": "mitan-jar-with-dependencies.jar",
        "type": "jar", "run_mode": "gui", "runtime": "java11",
        "description": "mitan 安全测试工具",
        "selected": True,
        "content": "启动后按工具内提示配置参数。",
    },
    "Navicat_Premium_16.2.11.0_64bit_Portable": {
        "name": "Navicat Premium 16",
        "rel": "navicat.exe",
        "type": "exe", "run_mode": "gui", "runtime": "",
        "description": "数据库管理与连接工具",
        "selected": True,
        "content": "启动后新建数据库连接。",
    },
    "proxifire": {
        "name": "Proxifier",
        "rel": "Proxifier.exe",
        "type": "exe", "run_mode": "gui", "runtime": "",
        "description": "强制代理与网络转发工具",
        "selected": True,
        "content": "启动后配置代理服务器和规则。",
    },
    "sqlmap": {
        "name": "sqlmap",
        "rel": "sqlmap.py",
        "type": "py", "run_mode": "console", "runtime": "python",
        "description": "SQL 注入检测与利用工具",
        "selected": True,
        "commands": [
            {"label": "基础检测", "command": '-u "http://<target>/?id=1" --batch', "note": "替换 <target> 为授权目标", "kind": "params"},
            {"label": "枚举数据库", "command": '-u "http://<target>/?id=1" --dbs', "note": "替换 <target> 为授权目标", "kind": "params"},
            {"label": "枚举表", "command": '-u "http://<target>/?id=1" --tables', "note": "替换 <target> 为授权目标", "kind": "params"},
        ],
        "content": "命令行工具，使用前请确认目标已授权。更多参数可执行 `python sqlmap.py -h` 查看。",
    },
    "tscanplus": {
        "name": "TscanPlus",
        "rel": "TscanPlus_Win_Amd64.exe",
        "type": "exe", "run_mode": "gui", "runtime": "",
        "description": "综合漏洞扫描工具",
        "selected": True,
        "content": "启动后按工具内提示配置扫描目标与 POC。",
    },
    "Webshell_Generate-1.2.6": {
        "name": "Webshell Generate 1.2.6",
        "rel": "Webshell_Generate-1.2.6.jar",
        "type": "jar", "run_mode": "gui", "runtime": "java17",
        "jvm_args": (
            "--module-path %TOOLBOX_ROOT%/runtime/Java_path/JavaFX_17/lib "
            "--add-modules javafx.controls,javafx.fxml "
            "-Djava.library.path=%TOOLBOX_ROOT%/runtime/Java_path/JavaFX_17/bin"
        ),
        "description": "WebShell 生成工具",
        "selected": True,
        "content": "启动后选择脚本类型与加密方式生成 Shell。需要 Java 17 + JavaFX 17（工具箱已内置 OpenJFX 17）。",
    },
    "weekpasswd": {
        "name": "WeekPasswd",
        "rel": "JUBILANT-WOLF-V2.0.1.exe",
        "type": "exe", "run_mode": "gui", "runtime": "",
        "description": "WeekPasswd（JUBILANT WOLF）",
        "selected": True,
        "content": "启动后按工具内提示配置字典与目标。",
    },
    "yakit": {
        "name": "Yakit",
        "rel": "Yakit.exe",
        "type": "exe", "run_mode": "gui", "runtime": "",
        "description": "Yak 语言驱动的安全测试平台",
        "selected": True,
        "content": "首次启动会初始化引擎与项目数据，按界面提示操作。",
    },
}

OPTIONAL: dict[str, dict[str, Any]] = {
    "burpsuite_pro": {
        "name": "Burp Suite Pro 2023.5.1（旧版）",
        "rel": "burpsuite_pro_v2023.5.1.jar",
        "type": "jar", "run_mode": "gui", "runtime": "java17",
        "description": "旧版 Burp Suite Pro，保留备用",
        "selected": False,
        "content": "旧版 jar，默认不导入；如需要可在扫描导入中勾选。",
    },
}

ADMIN_TOOLS = {"Dism++", "goby", "桌面运维助手"}

SKIP_DIRS = {
    "__pycache__", ".git", "node_modules", "jre", "jdk", "java", "python",
    "python3", "runtime", "site-packages", ".venv", "venv", "cache",
}
SKIP_NAMES = {
    "java.exe", "javaw.exe", "javac.exe", "jshell.exe", "python.exe",
    "pythonw.exe", "pip.exe", "node.exe", "ffmpeg.exe", "ffplay.exe",
    "ffprobe.exe", "7z.exe", "7za.exe", "7zr.exe", "unins000.exe",
    "uninstall.exe", "vcredist_x64.exe", "vcredist_x86.exe", "dxsetup.exe",
    "update.exe", "updater.exe", "crashpad_handler.exe", "chrome.exe",
    "msedge.exe", "cmd.exe", "powershell.exe", "wscript.exe",
}
README_NAMES = [
    "readme.md", "readme.txt", "readme", "使用说明.txt", "使用教程.txt",
    "说明.txt", "readme.markdown", "readme.mdown", "usage.txt",
]
EXTS = {".exe", ".jar", ".py", ".bat", ".cmd", ".ps1", ".vbs", ".lnk"}


def _skip_name(name: str) -> bool:
    n = name.lower()
    if n in SKIP_NAMES:
        return True
    return n.startswith("unins") or n.startswith("uninstall") or n.startswith("vcredist")


def _rel_to_root(p: Path) -> str:
    try:
        return p.resolve().relative_to(paths.APP_ROOT).as_posix()
    except (ValueError, OSError):
        return str(p)


def _find_readme(top_path: Path, preferred: str = "") -> Path | None:
    if preferred:
        p = top_path / preferred
        if p.is_file():
            return p
    for name in README_NAMES:
        p = top_path / name
        if p.is_file():
            return p
    best = None
    for dirpath, dirnames, filenames in os.walk(top_path):
        rel_depth = len(Path(dirpath).relative_to(top_path).parts)
        if rel_depth > 2:
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS]
        for fn in filenames:
            if fn.lower() in README_NAMES:
                p = Path(dirpath) / fn
                if best is None or len(p.parts) < len(best.parts):
                    best = p
    return best


def _extract_commands(text: str, stem: str) -> list[dict[str, Any]]:
    if not text:
        return []
    lines: list[str] = []
    for block in re.findall(r"```[^\n]*\n(.*?)```", text, re.S):
        for raw in block.splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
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
        if len(line) < 3 or len(line) > 500:
            continue
        if line in seen:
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


def _generic_content(name: str, description: str, extra: str = "") -> str:
    extra_line = f"\n{extra}\n" if extra else ""
    return (
        f"# {name}\n\n"
        f"## 简介\n{description}\n"
        f"{extra_line}\n"
        "## 启动\n在智恒工具箱中点击“运行”即可启动；需要命令行参数时，可在“命令”页签复制示例或直接带参运行。\n\n"
        "## 注意事项\n"
        "- 请仅在获得授权的环境中使用。\n"
        "- 首次启动如提示缺少依赖，请检查 `runtime` 目录和工具自带说明。\n"
        "- 预填命令只是示例，请按实际版本和参数调整。\n"
    )


def _candidate_from_curated(tool_name: str, tool_path: Path, entry: dict[str, Any],
                            category: str = "", group: str = "") -> dict[str, Any] | None:
    rel = entry.get("rel") or ""
    abs_path = tool_path / rel
    if not abs_path.is_file():
        return None
    tool_type = entry.get("type") or models.detect_type(str(abs_path))
    readme = _find_readme(tool_path, entry.get("readme_rel", ""))
    readme_text = storage.read_text(readme) if readme else ""
    doc = DOCS.get(tool_name) or {}
    commands: list[dict[str, Any]] = []
    for cmd in doc.get("commands") or []:
        commands.append({
            "label": cmd.get("label") or "示例",
            "command": cmd.get("command") or "",
            "note": cmd.get("note") or "",
            "kind": cmd.get("kind") or "params",
            "source": "curated",
        })
    for cmd in entry.get("commands") or []:
        if any(c["command"] == (cmd.get("command") or "") for c in commands):
            continue
        commands.append({
            "label": cmd.get("label") or "示例",
            "command": cmd.get("command") or "",
            "note": cmd.get("note") or "",
            "kind": cmd.get("kind") or "params",
            "source": "curated",
        })
    if readme_text:
        for cmd in _extract_commands(readme_text, abs_path.stem):
            if all(c["command"] != cmd["command"] for c in commands):
                commands.append(cmd)
    commands = commands[:10]
    content = build_markdown(entry.get("name") or tool_name, doc, readme_text,
                             entry.get("content") or "")
    rel_to_root = _rel_to_root(abs_path)
    try:
        size = abs_path.stat().st_size
    except OSError:
        size = 0
    key = f"{group}/{tool_name}/{rel}" if group else f"{tool_name}/{rel}"
    return {
        "key": key,
        "top": tool_name,
        "group": group,
        "category": category,
        "name": entry.get("name") or abs_path.stem,
        "rel": rel,
        "path": rel_to_root,
        "abs_path": str(abs_path),
        "type": tool_type,
        "run_mode": entry.get("run_mode") or models.default_run_mode(tool_type),
        "runtime": entry.get("runtime") or models.default_runtime(tool_type),
        "jvm_args": entry.get("jvm_args") or "",
        "admin_required": bool(entry.get("admin_required")) or tool_name in ADMIN_TOOLS,
        "description": entry.get("description") or "",
        "selected": bool(entry.get("selected", True)),
        "exists": True,
        "size": size,
        "readme": readme.name if readme else "",
        "readme_text": readme_text,
        "commands": commands,
        "tutorial": {
            "summary": doc.get("summary") or entry.get("description") or "",
            "commands": commands,
            "content": content,
            "links": doc.get("links") or [],
            "source": "curated+readme" if readme_text else "curated",
        },
    }


def _walk_candidates(top_path: Path) -> list[dict[str, Any]]:
    out = []
    for dirpath, dirnames, filenames in os.walk(top_path):
        rel_dir = Path(dirpath).relative_to(top_path)
        if len(rel_dir.parts) > 3:
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS]
        for fn in filenames:
            ext = Path(fn).suffix.lower()
            if ext not in EXTS or _skip_name(fn):
                continue
            p = Path(dirpath) / fn
            try:
                st = p.stat()
            except OSError:
                continue
            out.append({"path": p, "rel": str(p.relative_to(top_path)), "size": st.st_size, "ext": ext})
    return out


def _heuristic_candidate(tool_name: str, tool_path: Path, category: str = "",
                         group: str = "") -> dict[str, Any] | None:
    cands = _walk_candidates(tool_path)
    if not cands:
        return None
    stem = tool_name.lower().replace("_", "").replace("-", "")

    def score(c: dict[str, Any]) -> tuple:
        name = c["path"].stem.lower().replace("_", "").replace("-", "")
        depth = len(Path(c["rel"]).parts)
        same = 1 if name == stem or stem in name or name in stem else 0
        start = 1 if name in {"start", "main", "run", "launcher"} else 0
        return (same, start, -depth, c["size"])

    best = max(cands, key=score)
    p = best["path"]
    tool_type = models.detect_type(str(p))
    readme = _find_readme(tool_path)
    readme_text = storage.read_text(readme) if readme else ""
    doc = DOCS.get(tool_name) or {}
    commands: list[dict[str, Any]] = []
    for cmd in doc.get("commands") or []:
        commands.append({
            "label": cmd.get("label") or "示例",
            "command": cmd.get("command") or "",
            "note": cmd.get("note") or "",
            "kind": cmd.get("kind") or "params",
            "source": "curated",
        })
    for cmd in _extract_commands(readme_text, p.stem):
        if all(c["command"] != cmd["command"] for c in commands):
            commands.append(cmd)
    content = build_markdown(doc.get("name") or p.stem, doc, readme_text) if doc else _generic_content(
        p.stem, "从工具目录扫描到的可执行程序。", "")
    if not doc and readme_text:
        content += "\n\n---\n\n## 工具自带说明\n\n" + readme_text[:200000]
    rel_to_root = _rel_to_root(p)
    key = f"{group}/{tool_name}/{best['rel']}" if group else f"{tool_name}/{best['rel']}"
    return {
        "key": key,
        "top": tool_name,
        "group": group,
        "category": category,
        "name": doc.get("name") or p.stem,
        "rel": best["rel"],
        "path": rel_to_root,
        "abs_path": str(p),
        "type": tool_type,
        "run_mode": models.default_run_mode(tool_type),
        "runtime": models.default_runtime(tool_type),
        "jvm_args": "",
        "admin_required": tool_name in ADMIN_TOOLS,
        "description": doc.get("summary") or "",
        "selected": False,
        "exists": True,
        "size": best["size"],
        "readme": readme.name if readme else "",
        "readme_text": readme_text,
        "commands": commands,
        "tutorial": {
            "summary": doc.get("summary") or "",
            "commands": commands,
            "content": content,
            "links": doc.get("links") or [],
            "source": "readme" if readme_text else "template",
        },
    }


def scan_preview(root: str | Path | None = None) -> dict[str, Any]:
    root_path = Path(root) if root else paths.TOOLS_DIR
    if not root_path.is_absolute():
        root_path = paths.resolve_path(str(root_path)) or (paths.APP_ROOT / root_path)
    if not root_path.is_dir():
        raise FileNotFoundError(f"目录不存在：{root_path}")

    candidates: list[dict[str, Any]] = []
    skipped: list[str] = []
    for top in sorted(root_path.iterdir(), key=lambda p: p.name.lower()):
        if not top.is_dir():
            continue
        if top.name in {"插件"}:
            skipped.append(top.name)
            continue
        if top.name in GROUPS:
            category = GROUPS[top.name]
            for tool_dir in sorted(top.iterdir(), key=lambda p: p.name.lower()):
                if not tool_dir.is_dir():
                    continue
                if tool_dir.name in {"插件"}:
                    skipped.append(f"{top.name}/{tool_dir.name}")
                    continue
                entry = CURATED.get(tool_dir.name) or OPTIONAL.get(tool_dir.name)
                cand = None
                if entry:
                    cand = _candidate_from_curated(tool_dir.name, tool_dir, entry,
                                                   category=category, group=top.name)
                if cand is None:
                    cand = _heuristic_candidate(tool_dir.name, tool_dir,
                                                category=category, group=top.name)
                if cand:
                    candidates.append(cand)
                else:
                    skipped.append(f"{top.name}/{tool_dir.name}")
            continue
        entry = CURATED.get(top.name) or OPTIONAL.get(top.name)
        cand = None
        if entry:
            cand = _candidate_from_curated(top.name, top, entry)
        if cand is None:
            cand = _heuristic_candidate(top.name, top)
        if cand:
            candidates.append(cand)
        else:
            skipped.append(top.name)
    return {"root": str(root_path), "tools": candidates, "skipped": skipped}


def candidate_to_tool(cand: dict[str, Any], category: str = "") -> dict[str, Any]:
    return models.normalize_tool({
        "name": cand.get("name"),
        "category": category or cand.get("category") or "",
        "type": cand.get("type"),
        "path": cand.get("path"),
        "run_mode": cand.get("run_mode"),
        "runtime": cand.get("runtime"),
        "jvm_args": cand.get("jvm_args") or "",
        "admin_required": bool(cand.get("admin_required")),
        "description": cand.get("description") or "",
        "source": "local",
    })


def candidate_to_tutorial(cand: dict[str, Any]) -> dict[str, Any]:
    return models.normalize_tutorial(cand.get("tutorial") or {})
