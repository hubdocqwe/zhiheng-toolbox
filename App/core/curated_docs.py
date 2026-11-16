from __future__ import annotations

from typing import Any

DOCS: dict[str, dict[str, Any]] = {
    "AntSword": {
        "summary": "开源的跨平台 WebShell 管理工具",
        "steps": [
            "启动 AntSword Loader，进入主界面。",
            "右键添加 Shell，填写 URL、连接密码和编码器。",
            "连接后使用文件管理、虚拟终端等模块操作目标。",
            "需要扩展功能时，在插件市场安装插件。",
        ],
        "commands": [],
        "notes": ["仅用于已授权的网站管理或安全测试。", "编码器必须与服务端保持一致。"],
        "links": [{"label": "AntSword GitHub", "url": "https://github.com/AntSwordProject/AntSword"}],
    },
    "Behinder": {
        "summary": "动态二进制加密的 WebShell 管理工具",
        "steps": [
            "启动冰蝎，进入主界面。",
            "添加 Shell，选择服务端类型（PHP/JSP/ASPX 等）与加密器。",
            "连接后在文件管理、命令执行等模块中操作。",
            "服务端版本要与客户端加密方式匹配。",
        ],
        "commands": [],
        "notes": ["仅用于已授权的安全测试。", "首次连接失败时优先检查服务端类型和密钥。"],
        "links": [{"label": "Behinder GitHub", "url": "https://github.com/rebeyond/Behinder"}],
    },
    "BurpSuite_Pro_V2026.6": {
        "summary": "Web 渗透测试与抓包代理平台（中文加载版）",
        "steps": [
            "启动后浏览器代理设置为 127.0.0.1:8080（可在 Proxy 设置中修改）。",
            "访问 http://burp 下载并安装 CA 证书，才能解密 HTTPS。",
            "在 Proxy → HTTP history 查看请求，右键发送到 Repeater/Intruder。",
            "按需在 Extender 中加载扩展；本版本启动时会加载中文语言包。",
        ],
        "commands": [],
        "notes": ["仅用于已授权的 Web 测试。", "浏览器代理和证书要同时配置好。", "需要 Java 21（工具箱已内置）。"],
        "links": [{"label": "PortSwigger Burp", "url": "https://portswigger.net/burp"}],
    },
    "clash": {
        "summary": "代理客户端与规则管理",
        "steps": [
            "打开 Clash Verge，导入订阅链接或本地配置文件。",
            "在代理组中选择节点，选择规则/全局/直连模式。",
            "打开系统代理或 TUN 模式，让应用流量走代理。",
            "在连接页查看当前连接和延迟。",
        ],
        "commands": [],
        "notes": ["只使用你信任的订阅和节点。", "开启 TUN 模式通常需要管理员权限。"],
        "links": [{"label": "Clash Verge GitHub", "url": "https://github.com/clash-verge-rev/clash-verge-rev"}],
    },
    "Cobalt_Strike_4.7": {
        "summary": "红队协作与后渗透平台（客户端）",
        "steps": [
            "启动客户端，填写你自己的 Team Server 地址、端口和密码。",
            "连接后在 Listeners 中创建监听器。",
            "通过 Attacks → Packages 生成 Payload。",
            "在 Sessions 中管理已上线主机；仅限授权演练。",
        ],
        "commands": [],
        "notes": ["必须连接你自己的 Team Server。", "仅用于授权的红队演练，禁止未授权使用。"],
        "links": [{"label": "Cobalt Strike", "url": "https://www.cobaltstrike.com/"}],
    },
    "d_safe_2.1.7.5": {
        "summary": "D-Safe 管理端",
        "steps": [
            "启动 D_Safe_Manage.exe，进入管理界面。",
            "按界面提示配置目标或本地服务参数。",
            "具体功能以当前版本界面为准。",
        ],
        "commands": [],
        "notes": ["仅用于授权环境。", "不同版本界面可能不同。"],
        "links": [],
    },
    "dddd": {
        "summary": "dddd（二开版）漏洞扫描与利用工具",
        "steps": [
            "启动 dddd-next.exe。",
            "填写目标地址/网段，选择扫描或利用模块。",
            "查看扫描结果，按需导出报告。",
        ],
        "commands": [],
        "notes": ["仅用于授权目标。", "利用模块可能产生实际影响，先在测试环境验证。"],
        "links": [{"label": "dddd GitHub", "url": "https://github.com/SleepingBag945/dddd"}],
    },
    "dirsearch": {
        "summary": "目录扫描与 403 绕过工具",
        "steps": [
            "在工具箱中点击运行，或在工具目录执行 python dirsearch.py。",
            "用 -u 指定目标 URL，按需加 -b/-j/-z 参数。",
            "扫描结果和报告保存在工具目录的 reports 下。",
            "先确认目标已授权，再调整线程和字典。",
        ],
        "commands": [
            {"label": "目录扫描 + 403 绕过", "command": '-u "http://<target>/" -b yes', "note": "替换 <target> 为授权目标", "kind": "params"},
            {"label": "目录扫描 + JS 提取", "command": '-u "http://<target>/" -j yes', "note": "替换 <target> 为授权目标", "kind": "params"},
            {"label": "扫描 + 指纹识别", "command": '-u "http://<target>/" -z yes', "note": "替换 <target> 为授权目标", "kind": "params"},
        ],
        "notes": ["默认不启用 jsfind 和 403bypass。", "参数示例请按实际版本调整。", "仅用于授权目标。"],
        "links": [{"label": "dirsearch GitHub", "url": "https://github.com/maurosoria/dirsearch"}],
    },
    "finalshell": {
        "summary": "SSH / 服务器管理客户端",
        "steps": [
            "启动 FinalShell，点击新建连接。",
            "填写主机、端口、用户名和认证方式。",
            "保存会话后可打开终端、SFTP 和服务器监控。",
        ],
        "commands": [],
        "notes": ["保存的凭据请妥善保管。", "连接生产服务器前确认授权。"],
        "links": [{"label": "FinalShell 官网", "url": "https://www.hostbuf.com/"}],
    },
    "fscan": {
        "summary": "内网综合扫描工具",
        "steps": [
            "在工具箱中点击运行，打开命令行窗口。",
            "用 -h 指定目标 IP、域名或网段。",
            "用 -p 指定端口，-o 输出结果到文件。",
            "执行 fscan.exe -h 查看当前版本完整参数。",
        ],
        "commands": [
            {"label": "快速扫描", "command": "-h <target>", "note": "替换 <target> 为目标 IP 或域名", "kind": "params"},
            {"label": "网段扫描并保存", "command": "-h <target>/24 -o result.txt", "note": "替换 <target> 为授权网段", "kind": "params"},
            {"label": "指定端口", "command": "-h <target> -p 80,443,8080", "note": "替换 <target> 为目标 IP", "kind": "params"},
        ],
        "notes": ["仅用于授权范围内的资产。", "扫描前确认不会影响生产网络。"],
        "links": [{"label": "fscan GitHub", "url": "https://github.com/shadow1ng/fscan"}],
    },
    "Godzilla": {
        "summary": "WebShell 管理工具",
        "steps": [
            "启动哥斯拉，进入主界面。",
            "生成或添加 Shell，选择服务端类型和加密器。",
            "连接后在文件管理、命令执行等模块中操作。",
        ],
        "commands": [],
        "notes": ["仅用于已授权的安全测试。", "客户端与服务端版本/加密方式要匹配。"],
        "links": [{"label": "Godzilla GitHub", "url": "https://github.com/BeichenDream/Godzilla"}],
    },
    "LiqunKit_1.5.1": {
        "summary": "LiqunKit 漏洞利用工具箱",
        "steps": [
            "启动 LiqunKit，选择数据库类型或利用模块。",
            "填写目标地址、端口和认证信息。",
            "按模块提示执行检测/利用，并查看输出。",
        ],
        "commands": [],
        "notes": ["仅用于授权环境。", "利用前先在测试环境确认影响。"],
        "links": [],
    },
    "mitan": {
        "summary": "mitan 安全测试工具",
        "steps": [
            "启动 mitan，进入主界面。",
            "配置目标、字典、线程等参数。",
            "运行任务并查看结果；按需导出。",
        ],
        "commands": [],
        "notes": ["仅用于授权目标。", "高线程可能影响目标稳定性。"],
        "links": [],
    },
    "Navicat_Premium_16.2.11.0_64bit_Portable": {
        "summary": "数据库管理与连接工具",
        "steps": [
            "启动 Navicat，点击连接 → 新建连接。",
            "选择数据库类型，填写主机、端口、用户名和密码。",
            "测试连接后保存；在表/查询窗口中管理数据。",
        ],
        "commands": [],
        "notes": ["生产数据库操作前先备份。", "只连接你有权限管理的数据库。"],
        "links": [{"label": "Navicat 官网", "url": "https://www.navicat.com/"}],
    },
    "proxifire": {
        "summary": "强制代理与网络转发工具",
        "steps": [
            "启动 Proxifier，打开 Profile → Proxy Servers。",
            "添加代理服务器（地址、端口、协议、认证）。",
            "在 Proxification Rules 中配置哪些应用/目标走代理。",
            "启用规则并在 Connections 中查看连接日志。",
        ],
        "commands": [],
        "notes": ["只代理你有权限测试的流量。", "规则优先级从上到下匹配。"],
        "links": [{"label": "Proxifier 官网", "url": "https://www.proxifier.com/"}],
    },
    "sqlmap": {
        "summary": "SQL 注入检测与利用工具",
        "steps": [
            "在工具箱中点击运行，打开命令行窗口。",
            "用 -u 指定带参数的 URL，先用 --batch 做非交互检测。",
            "确认注入点后按需使用 --dbs/--tables/--dump。",
            "执行 python sqlmap.py -h 查看完整参数。",
        ],
        "commands": [
            {"label": "基础检测", "command": '-u "http://<target>/?id=1" --batch', "note": "替换 <target> 为授权目标", "kind": "params"},
            {"label": "枚举数据库", "command": '-u "http://<target>/?id=1" --dbs', "note": "替换 <target> 为授权目标", "kind": "params"},
            {"label": "枚举表", "command": '-u "http://<target>/?id=1" --tables', "note": "替换 <target> 为授权目标", "kind": "params"},
        ],
        "notes": ["仅用于授权目标。", "不要对生产库执行破坏性操作。"],
        "links": [{"label": "sqlmap 官网", "url": "https://sqlmap.org/"}],
    },
    "tscanplus": {
        "summary": "综合漏洞扫描工具",
        "steps": [
            "启动 TscanPlus，新建扫描任务。",
            "填写目标地址/网段，选择端口、POC 和并发参数。",
            "开始扫描，查看漏洞结果和报告。",
        ],
        "commands": [],
        "notes": ["仅用于授权资产。", "POC 扫描可能触发告警，先确认时间窗口。"],
        "links": [{"label": "TscanPlus", "url": "https://tscan.cn/"}],
    },
    "Webshell_Generate-1.2.6": {
        "summary": "WebShell 生成工具",
        "steps": [
            "启动 Webshell Generate，选择脚本类型。",
            "选择加密器/编码方式，生成 Shell 内容。",
            "保存生成结果，并按目标环境做兼容性测试。",
            "该工具需要 Java 17 + JavaFX 17（工具箱已内置 OpenJFX 17）。",
        ],
        "commands": [],
        "notes": ["仅用于授权环境。", "生成内容不要上传到未授权服务器。"],
        "links": [],
    },
    "weekpasswd": {
        "summary": "WeekPasswd（JUBILANT WOLF）",
        "steps": [
            "启动程序，按界面配置目标、字典和协议。",
            "选择任务参数后开始运行。",
            "查看结果并按需导出。",
        ],
        "commands": [],
        "notes": ["仅用于授权目标。", "字典和线程参数会影响成功率与稳定性。"],
        "links": [],
    },
    "yakit": {
        "summary": "Yak 语言驱动的安全测试平台",
        "steps": [
            "启动 Yakit，新建项目。",
            "使用 MITM 抓包、端口扫描、插件等模块。",
            "在项目中保存请求/结果，按需导出报告。",
        ],
        "commands": [],
        "notes": ["仅用于授权测试。", "首次启动会初始化引擎和项目数据。"],
        "links": [{"label": "Yakit 官网", "url": "https://www.yaklang.com/"}],
    },
    "burpsuite_pro": {
        "summary": "旧版 Burp Suite Pro，保留备用",
        "steps": ["启动后配置浏览器代理和 CA 证书。", "在 Proxy/Repeater 中测试授权目标。"],
        "commands": [],
        "notes": ["旧版本，默认不导入。", "需要 Java 17。"],
        "links": [{"label": "PortSwigger Burp", "url": "https://portswigger.net/burp"}],
    },
}


def build_markdown(name: str, doc: dict[str, Any] | None, readme: str = "", extra: str = "") -> str:
    doc = doc or {}
    lines = [f"# {name}", "", "## 简介", doc.get("summary") or "按工具实际功能使用。", ""]
    steps = doc.get("steps") or []
    if steps:
        lines += ["## 基本使用", ""]
        lines += [f"{i + 1}. {step}" for i, step in enumerate(steps)]
        lines.append("")
    commands = doc.get("commands") or []
    if commands:
        lines += ["## 常用命令", ""]
        for cmd in commands:
            text = f"- **{cmd.get('label') or '示例'}**：`{cmd.get('command') or ''}`"
            if cmd.get("note"):
                text += f" — {cmd['note']}"
            lines.append(text)
        lines.append("")
    notes = doc.get("notes") or []
    if notes:
        lines += ["## 注意事项", ""]
        lines += [f"- {note}" for note in notes]
        lines.append("")
    links = doc.get("links") or []
    if links:
        lines += ["## 参考链接", ""]
        for link in links:
            if link.get("url"):
                lines.append(f"- [{link.get('label') or link['url']}]({link['url']})")
        lines.append("")
    if extra:
        lines += [extra, ""]
    if readme:
        lines += ["---", "", "## 工具自带说明", "", readme[:200000]]
    return "\n".join(lines).strip() + "\n"
