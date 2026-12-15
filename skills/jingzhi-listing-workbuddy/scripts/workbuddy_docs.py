"""Adapt shared listing instructions for the standalone Windows installation."""

import re

BRIDGE = "& $py -I -B -X utf8 $bridge"
RECEIPT = (
    "核对本次暂存目录的 `verification.json`。要求 `engine` 为 `workbuddy-native`、"
    "`native_verified` 为 `true`、`uploaded` 为 `false`，"
    "且 `native_sha256` 和 `sha256` 均与最终文件的 SHA-256 一致。"
    "检查工作表中已缓存的错误值，不重新计算公式。涉及依赖修改单元格的公式时，还须在表格软件中复核计算结果。"
    "使用独立版专用的版本台账路径，旧版回执与台账保持不动。历史工作簿可作为同店查重来源。"
)
BOOK = f"""## 执行

按技能入口完成环境检查。`$job` 指向本次任务 JSON，暂存目录须为尚未创建的本地绝对路径，输出文件保存在暂存目录之外。

```powershell
$newLocalScratch = Join-Path $env:TEMP ('jingzhi-' + [guid]::NewGuid().ToString('N'))
{BRIDGE} book $job $newLocalScratch
if ($LASTEXITCODE -ne 0) {{ throw '制表或核验失败，停止登记和交付' }}
```

`book` 用 lxml 修改原工作簿的指定 XML，保留其他部件，再由 openpyxl 独立回读，核对工作表、请求值及公式错误。openpyxl 仅用于读取。查看 `preview.json` 中按 `previews` 指定范围抽取的单元格。每段最多 10000 格，省略范围时抽取各受影响工作表的 `A1:F5`。如需检查版式，可用本机表格软件只读打开新版，不保存。单元格抽样无法证明版式正确。

{RECEIPT}核验失败或文件变化时停止，不得手改报告。连续改表从[最新版本指针](history-and-versions.md)解析当前文件。登记前将回执原样复制到长期保留的本版业务目录，核对实际业务数据后再显式登记新版。

"""
GUIDE = """读[业务规则](references/business-rules.md)和[表格执行接口](references/workbook-io.md)。按外层 SKILL.md 的 PowerShell 入口调用本机命令。

- 拼多多 `business` 从已验证清单、显式批次设置和已选基底生成表格任务 JSON，只读 Excel。用 `book` 将任务写入全新工作簿并独立回读核验。
"""
CHECKS = """## 本地核验

用只读基底和全新路径分别检查批量制表与单字段修改。核对表头、预期值、工作表、公式、样式、批注及未修改部件，确认源文件哈希不变。检查同名输出保护。按[表格执行接口](workbook-io.md)核对实际输出、抽样数据和本次回执。环境自检不能替代实际制表。

结合用户资料审阅产品、基底、配置、PSD、标题及图像。脚本负责计算、复制、写表和自动核验。仅报告本次实际验证的范围，不推断软件已导入或商品已发布。

"""


def _section(text: str, start: str, end: str, replacement: str) -> str:
    """Keep the next section intact and flag upstream structure changes."""
    first = text.index(start)
    last = text.index(end, first + len(start))
    return text[:first] + replacement + text[last:]


def _guide(text: str) -> str:
    text = text[text.index("# 精制素材分配与上架表") :]
    text = _section(
        text, "读[业务规则](references/business-rules.md)、", "- 不把最新表", GUIDE
    )
    text = _section(
        text,
        "- 默认新增表另存",
        "- 模板修复",
        "- 仅另存全新文件，保留原件及旧版，不关闭用户文档。\n",
    )
    return (
        text.replace(
            "本仓库附带的独立技能`jingzhi-psd-maintenance`",
            "[编辑入口诊断](references/editor-routing.md)",
        )
        .replace("Artifact结果", "制表结果")
        .replace("经Artifact保存后重开", "经`book`保存后独立回读")
    )


def _workbook(text: str) -> str:
    text = _section(
        text, "每次开始需读取", "## 输入 JSON", "使用本机 `book` 命令执行。\n\n"
    )
    text = _section(
        text,
        "明确授权原地修改",
        "## 变更与核验失效",
        "始终另存全新输出文件，禁止覆盖原件或旧成果。不要关闭用户文档。\n\n" + BOOK,
    )
    return (
        (text.partition("## 测试")[0].rstrip() + "\n")
        .replace("默认只写", "只写")
        .replace("Artifact写入/保真/最终重开", "原生写入与独立回读")
        .replace("旧Artifact结果", "旧制表结果")
        .replace("三阶段", "完整")
        .replace("Artifact中间表、", "")
        .replace("artifact_verified", "native_verified")
        .replace("Artifact 回读", "独立回读")
    )


def _history(text: str) -> str:
    text = _section(
        text,
        "只有明确授权才原地改业务表",
        "新批上架状态",
        "始终另存新版，不绕过漂移检查。\n\n",
    )
    return _section(
        text,
        "先完成[表格执行接口]",
        "```text",
        "先完成[表格执行接口](workbook-io.md)中的 `book` 核验。"
        + RECEIPT
        + "登记和解析仅接受本机原生核验记录。保留每版报告，不清理已登记的证据。\n\n",
    )


def _verification(text: str) -> str:
    text = _section(text, "## 可重复检查", "## 每批内容与证据核对", CHECKS)
    text = _section(
        text,
        "，执行skill-creator",
        "## 编辑入口问题",
        "。勿把案例当成本批运行记录。\n\n",
    )
    return text.replace("旧回执或旧Artifact的PASS", "旧回执")


def render(source_text: str, filename: str) -> str:
    """Render one shared Markdown file without modifying the source checkout."""
    source_text = source_text.replace("\r\n", "\n")
    handlers = {
        "GUIDE.md": _guide,
        "workbook-io.md": _workbook,
        "history-and-versions.md": _history,
        "verification.md": _verification,
    }
    text = handlers[filename](source_text) if filename in handlers else source_text
    if filename == "allocation-config.md":
        text = _section(text, "```text\npython -m unittest", "测试不生成栅格素材", "")
    elif filename == "template-profiles.md":
        text = text.replace(
            "python scripts/template_cache.py",
            r"& $py -I -B -X utf8 (Join-Path $rt.core 'scripts\template_cache.py')",
        )
    elif filename == "business-rules.md":
        text = text.replace("后续交给workbook.mjs", "后续交给 `book`")
    elif filename == "tiktok-indonesia.md":
        text = text.replace(
            "python -X utf8 scripts/pricing_api.py",
            r"& $py -I -B -X utf8 (Join-Path $rt.core 'scripts\pricing_api.py')",
        )
        text = text.replace("使用当前表格技能和", "使用")
        text = _section(
            text,
            "再经`workbook.mjs`",
            "无需为这份规则",
            "再用 `book` 另存并独立回读。\n",
        )
    text = re.sub(
        r"python scripts/(allocate|business|listing_state|ready_book)\.py\b", BRIDGE + r" \1", text
    )
    return text.replace("```text\n& $py", "```powershell\n& $py")
