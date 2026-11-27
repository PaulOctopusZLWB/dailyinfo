import re
from collections import Counter

from info_radar.directions import DIRECTIONS


REQUIRED_SECTIONS = ("## 核心阅读区", "## 深度阅读区", "## 证据区")
REQUIRED_DATA_SECTION = "## 数据截止与发布校验"
REQUIRED_EVIDENCE_FIELDS = (
    "- 原文标题：",
    "- 原文：",
    "- 来源分类：",
    "- 来源类型：",
    "- 发布时间：",
    "- 方向：",
    "- 软文风险：",
)
MAX_CORE_DEEP_LINKS = 3
FORBIDDEN_CORE_MARKERS = (
    "初步核心论述",
    "初步推荐理由",
    "原始摘录",
    "材料主张：",
    "核心论述：围绕",
    "值得推荐：它与",
    "证据类型为",
    "该来源围绕",
    "提供新的可核验线索",
    "当前结论只覆盖候选材料呈现的事实",
    "它能转化为明确的核验动作",
    "适合进入今日决策阅读",
    "该来源提供可追溯的单源增量",
    "后续动作是回到原文核机制",
    "提出了一个值得跟踪的方向",
)
RAW_SOURCE_MARKERS = (
    "Full Changelog:",
    "## What's Changed",
    "### Features",
    "### Bug Fixes",
    "<p>",
    "</p>",
)
REQUIRED_DEEP_FIELDS = (
    "核心论点：",
    "对我们的影响：",
    "- 推荐理由：",
    "- 证据强度：",
    "- 风险提示：",
)
CORE_ENTRY_HEADING_RE = re.compile(r"^###\s+\d+\.\s+.+$", re.MULTILINE)
CORE_ENTRY_BLOCK_RE = re.compile(
    r"^(###\s+(\d+)\.\s+[^\n]+)(.*?)(?=^###\s+\d+\.|\Z)",
    re.MULTILINE | re.DOTALL,
)
DEEP_ENTRY_HEADING_RE = re.compile(r"^###\s+(D\d+)\.\s+.+$", re.MULTILINE)
DEEP_ENTRY_BLOCK_RE = re.compile(
    r"^(###\s+D\d+\.\s+[^\n]+)(.*?)(?=^###\s+D\d+\.|\Z)",
    re.MULTILINE | re.DOTALL,
)
EVIDENCE_ENTRY_HEADING_RE = re.compile(r"^###\s+(E\d+)\.\s+.+$", re.MULTILINE)
CLICKABLE_LINK_RE = re.compile(r"(\[「link」\]\([^)]+\)|\[\[[^\]]+\|「link」\]\])")
CORE_TO_DEEP_LINK_RE = re.compile(r"(\[「link」\]\(#D\d+[^)]*\)|\[\[#D\d+[^\]]*\|「link」\]\])")
DEEP_LINK_ID_RE = re.compile(r"(\[\[[^\]]*#(D\d+)[^\]]*\]\]|\[[^\]]+\]\(#(D\d+)[^)]*\))")
EVIDENCE_LINK_ID_RE = re.compile(r"(\[\[[^\]]*#(E\d+)[^\]]*\]\]|\[[^\]]+\]\(#(E\d+)[^)]*\))")
DEEP_TO_EVIDENCE_LINK_RE = re.compile(r"(\[「证据」\]\(#E\d+[^)]*\)|\[\[#E\d+[^\]]*\|「证据」\]\])")


class PublishValidationError(ValueError):
    pass


def validate_processed_morning_brief(markdown: str) -> None:
    missing = [section for section in REQUIRED_SECTIONS if section not in markdown]
    if missing:
        raise PublishValidationError(f"缺少必需章节：{', '.join(missing)}")
    _validate_section_order(markdown)

    core = _section(markdown, "## 核心阅读区", "## 深度阅读区")
    deep = _section(markdown, "## 深度阅读区", "## 证据区")
    evidence = _section(markdown, "## 证据区", REQUIRED_DATA_SECTION)
    if not core.strip():
        raise PublishValidationError("核心阅读区为空")
    if not deep.strip():
        raise PublishValidationError("深度阅读区为空")
    if not evidence.strip():
        raise PublishValidationError("证据区为空")

    bad_markers = [marker for marker in FORBIDDEN_CORE_MARKERS if marker in core or marker in deep]
    if bad_markers:
        raise PublishValidationError(f"核心阅读区包含未加工候选包痕迹：{', '.join(bad_markers)}")

    if len(re.findall(r"[\u4e00-\u9fff]", core)) < 80:
        raise PublishValidationError("核心阅读区中文信息量不足")
    if len(re.findall(r"[\u4e00-\u9fff]", deep)) < 80:
        raise PublishValidationError("深度阅读区中文信息量不足")

    headings_without_link = [
        heading for heading in CORE_ENTRY_HEADING_RE.findall(core) if not CLICKABLE_LINK_RE.search(heading)
    ]
    if headings_without_link:
        raise PublishValidationError("核心阅读区条目缺少可点击「link」")

    headings_without_deep_link = [
        heading for heading in CORE_ENTRY_HEADING_RE.findall(core) if not CORE_TO_DEEP_LINK_RE.search(heading)
    ]
    if headings_without_deep_link:
        raise PublishValidationError("核心阅读区条目必须链接到深度阅读区 D 卡")
    _validate_core_deep_link_fanout(core)

    deep_heading_lines = [match.group(0) for match in DEEP_ENTRY_HEADING_RE.finditer(deep)]
    if not deep_heading_lines:
        raise PublishValidationError("深度阅读区缺少 D 编号条目")
    deep_headings_without_evidence_link = [
        heading for heading in deep_heading_lines if not DEEP_TO_EVIDENCE_LINK_RE.search(heading)
    ]
    if deep_headings_without_evidence_link:
        raise PublishValidationError("深度阅读区条目缺少可点击「证据」链接")

    _validate_localized_headings(core, deep, evidence)
    _validate_no_direction_headers(markdown)
    _validate_core_blocks(core)
    _validate_deep_blocks(deep)
    _validate_evidence_blocks(evidence)
    _validate_referential_integrity(core, deep, evidence)
    _validate_no_raw_source_dump(core, deep)
    _validate_no_repeated_boilerplate(core, deep)
    _validate_data_section(markdown)


def _validate_localized_headings(core: str, deep: str, evidence: str) -> None:
    headings = (
        [("核心阅读区", heading) for heading in CORE_ENTRY_HEADING_RE.findall(core)]
        + [("深度阅读区", match.group(0)) for match in DEEP_ENTRY_HEADING_RE.finditer(deep)]
        + [("证据区", match.group(0)) for match in EVIDENCE_ENTRY_HEADING_RE.finditer(evidence)]
    )
    for section, heading in headings:
        visible = re.split(r"\[\[#|\[「", heading, maxsplit=1)[0]
        visible = re.sub(r"^###\s+(?:D|E)?\d+\.\s+", "", visible).strip()
        chinese = len(re.findall(r"[\u4e00-\u9fff]", visible))
        latin = len(re.findall(r"[A-Za-z]", visible))
        if chinese < 4 or (latin and chinese / (chinese + latin) < 0.25):
            raise PublishValidationError(f"{section}标题必须中文化并写成判断：{visible}")


def _validate_no_direction_headers(markdown: str) -> None:
    direction_names = "|".join(re.escape(value) for value in DIRECTIONS.values())
    patterns = (
        r"^\*\*方向：[^\n]+\*\*\s*$",
        rf"^###\s+(?:{direction_names})\s*$",
    )
    if any(re.search(pattern, markdown, re.MULTILINE) for pattern in patterns):
        raise PublishValidationError("不要插入自由方向分组标题；Web 会按证据方向自动分组")


def _validate_core_blocks(core: str) -> None:
    blocks = CORE_ENTRY_BLOCK_RE.findall(core)
    if not blocks:
        raise PublishValidationError("核心阅读区缺少编号条目")
    for _, number, body in blocks:
        chinese = len(re.findall(r"[\u4e00-\u9fff]", body))
        if chinese < 45:
            raise PublishValidationError(f"核心阅读区第 {number} 条中文论述不足")


def _validate_deep_blocks(deep: str) -> None:
    blocks = DEEP_ENTRY_BLOCK_RE.findall(deep)
    if not blocks:
        raise PublishValidationError("深度阅读区缺少 D 编号条目")
    for heading, body in blocks:
        deep_id_match = re.search(r"###\s+(D\d+)\.", heading)
        deep_id = deep_id_match.group(1) if deep_id_match else "未知"
        missing = [field for field in REQUIRED_DEEP_FIELDS if field not in body]
        if missing:
            raise PublishValidationError(f"深度阅读区 {deep_id} 缺少字段：{', '.join(missing)}")
        chinese = len(re.findall(r"[\u4e00-\u9fff]", body))
        if chinese < 70:
            raise PublishValidationError(f"深度阅读区 {deep_id} 中文提炼不足")


def _validate_evidence_blocks(evidence: str) -> None:
    matches = list(EVIDENCE_ENTRY_HEADING_RE.finditer(evidence))
    if not matches:
        raise PublishValidationError("证据区缺少 E 编号条目")
    allowed_directions = set(DIRECTIONS.values())
    for index, match in enumerate(matches):
        evidence_id = match.group(1)
        end = matches[index + 1].start() if index + 1 < len(matches) else len(evidence)
        body = evidence[match.end() : end]
        missing = [field for field in REQUIRED_EVIDENCE_FIELDS if field not in body]
        if missing:
            raise PublishValidationError(f"证据区 {evidence_id} 缺少字段：{', '.join(missing)}")
        direction_match = re.search(r"^- 方向：\s*(.+?)\s*$", body, re.MULTILINE)
        direction = direction_match.group(1).strip() if direction_match else ""
        if direction not in allowed_directions:
            raise PublishValidationError(f"证据区 {evidence_id} 使用了未注册方向：{direction}")


def _validate_referential_integrity(core: str, deep: str, evidence: str) -> None:
    deep_ids_list = [match.group(1) for match in DEEP_ENTRY_HEADING_RE.finditer(deep)]
    dup_deep = [item_id for item_id, cnt in Counter(deep_ids_list).items() if cnt > 1]
    if dup_deep:
        raise PublishValidationError(f"深度阅读区存在重复编号：{', '.join(sorted(dup_deep))}")

    evidence_ids_list = [match.group(1) for match in EVIDENCE_ENTRY_HEADING_RE.finditer(evidence)]
    dup_ev = [item_id for item_id, cnt in Counter(evidence_ids_list).items() if cnt > 1]
    if dup_ev:
        raise PublishValidationError(f"证据区存在重复编号：{', '.join(sorted(dup_ev))}")

    deep_id_set = set(deep_ids_list)
    evidence_id_set = set(evidence_ids_list)

    for heading, number, body in CORE_ENTRY_BLOCK_RE.findall(core):
        referenced_deep = _unique_link_ids(f"{heading}\n{body}", DEEP_LINK_ID_RE)
        dangling = [did for did in referenced_deep if did not in deep_id_set]
        if dangling:
            raise PublishValidationError(
                f"核心阅读区第 {number} 条指向不存在的深读卡：{', '.join(dangling)}"
            )

    for heading, body in DEEP_ENTRY_BLOCK_RE.findall(deep):
        deep_id_match = re.search(r"###\s+(D\d+)\.", heading)
        deep_id = deep_id_match.group(1) if deep_id_match else "未知"
        referenced_ev = _unique_link_ids(f"{heading}\n{body}", EVIDENCE_LINK_ID_RE)
        dangling = [eid for eid in referenced_ev if eid not in evidence_id_set]
        if dangling:
            raise PublishValidationError(
                f"深度阅读区 {deep_id} 指向不存在的证据卡：{', '.join(dangling)}"
            )


def _validate_no_raw_source_dump(core: str, deep: str) -> None:
    leaked = [marker for marker in RAW_SOURCE_MARKERS if marker in core or marker in deep]
    if leaked:
        raise PublishValidationError(f"加工区包含原始网页或 changelog 片段：{', '.join(leaked)}")


def _validate_no_repeated_boilerplate(core: str, deep: str) -> None:
    payloads: list[str] = []
    for raw_line in (core + "\n" + deep).splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if not line or line.startswith("###") or line.startswith("深读入口："):
            continue
        line = re.sub(r"^(?:核心论点|对我们的影响|推荐理由)：\s*", "", line)
        if len(line) >= 28 and len(re.findall(r"[\u4e00-\u9fff]", line)) >= 16:
            payloads.append(line)
    repeated = [text for text, count in Counter(payloads).items() if count >= 3]
    if repeated:
        raise PublishValidationError(f"加工区存在跨卡片重复套话：{repeated[0][:60]}")


def _validate_section_order(markdown: str) -> None:
    positions = [markdown.find(section) for section in REQUIRED_SECTIONS]
    if positions != sorted(positions):
        raise PublishValidationError("晨报章节顺序必须是：核心阅读区、深度阅读区、证据区")


def _validate_data_section(markdown: str) -> None:
    position = markdown.find(REQUIRED_DATA_SECTION)
    if position == -1:
        raise PublishValidationError(f"缺少必需章节：{REQUIRED_DATA_SECTION}")
    if position < markdown.find("## 证据区"):
        raise PublishValidationError("数据截止与发布校验必须位于证据区之后")


def _section(markdown: str, start_marker: str, end_marker: str) -> str:
    start = markdown.find(start_marker)
    if start == -1:
        return ""
    start += len(start_marker)
    if not end_marker:
        return markdown[start:]
    end = markdown.find(end_marker, start)
    if end == -1:
        return markdown[start:]
    return markdown[start:end]


def _validate_core_deep_link_fanout(core: str) -> None:
    for heading, number, body in CORE_ENTRY_BLOCK_RE.findall(core):
        deep_ids = _unique_link_ids(f"{heading}\n{body}", DEEP_LINK_ID_RE)
        if len(deep_ids) > MAX_CORE_DEEP_LINKS:
            raise PublishValidationError(
                f"核心阅读区单条判断最多显性关联 {MAX_CORE_DEEP_LINKS} 个深读证据："
                f"第 {number} 条关联 {len(deep_ids)} 个"
            )


def _unique_link_ids(text: str, pattern: re.Pattern) -> list[str]:
    ids: list[str] = []
    for match in pattern.finditer(text):
        item_id = match.group(2) or match.group(3)
        if item_id and item_id not in ids:
            ids.append(item_id)
    return ids
