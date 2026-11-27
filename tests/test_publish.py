import pytest

from info_radar.publish import PublishValidationError, validate_processed_morning_brief


def test_publish_rejects_core_entries_with_more_than_three_explicit_deep_links() -> None:
    markdown = (
        "# 2026-07-01 信息雷达晨报\n\n"
        "## 核心阅读区\n\n"
        "### 1. Agent 工程治理需要拆成多个独立判断 [[#D1. Agent 运行态治理|「link」]]\n"
        "今天的候选材料显示，agent 工程正在同时进入运行态治理、任务复现、平台稳定性和成本控制四条线索。"
        "如果把这些材料硬合成一个大判断，读者只能看到模糊方向，看不到内部论点的差异，也无法判断哪条证据真正支撑了哪一个决策。"
        "因此核心阅读区应该把不同论点离散成多个判断，每个判断只显性绑定少量最关键证据。\n\n"
        "推荐理由：这个约束能让晨报从来源罗列升级为观点沉淀，避免一个判断吞掉过多材料。"
        "它也迫使加工过程说明证据和观点之间的精确关系，便于读者继续深读和复盘。\n\n"
        "深读入口：[[#D1. Agent 运行态治理|D1]] · [[#D2. Agent 任务复现|D2]] · "
        "[[#D3. Agent 平台稳定性|D3]] · [[#D4. Agent 成本控制|D4]]\n\n"
        "## 深度阅读区\n\n"
        "### D1. Agent 运行态治理 [[#E1. Agent 运行态治理|「证据」]]\n"
        "这张卡讨论运行态治理如何影响 agent 产品边界。\n\n"
        "### D2. Agent 任务复现 [[#E2. Agent 任务复现|「证据」]]\n"
        "这张卡讨论任务复现如何影响 agent 评测可信度。\n\n"
        "### D3. Agent 平台稳定性 [[#E3. Agent 平台稳定性|「证据」]]\n"
        "这张卡讨论平台稳定性如何影响 agent 采用决策。\n\n"
        "### D4. Agent 成本控制 [[#E4. Agent 成本控制|「证据」]]\n"
        "这张卡讨论成本控制如何影响 agent 的真实部署。\n\n"
        "## 证据区\n\n"
        "### E1. Agent 运行态治理\n"
        "- 来源：https://example.com/agent-runtime\n\n"
        "### E2. Agent 任务复现\n"
        "- 来源：https://example.com/agent-replay\n\n"
        "### E3. Agent 平台稳定性\n"
        "- 来源：https://example.com/agent-stability\n\n"
        "### E4. Agent 成本控制\n"
        "- 来源：https://example.com/agent-cost\n\n"
        "## 数据截止与发布校验\n\n"
        "- 本文是测试快照。\n"
    )

    with pytest.raises(PublishValidationError, match="最多显性关联 3 个"):
        validate_processed_morning_brief(markdown)


def _valid_report(*, core_title: str = "Agent 运行边界需要显式验收", deep_title: str = "运行终态必须进入控制流", deep_body: str | None = None) -> str:
    deep_body = deep_body or (
        "核心论点：研究指出，Agent 执行失败不能被折叠为空响应，运行时必须保留终态、错误原因和实际副作用。\n\n"
        "对我们的影响：内部执行合同应统一记录成功、失败和中断状态，并用真实文件或外部动作复核副作用。\n\n"
        "- 推荐理由：它给出了可直接转化为回归测试的失败机制和验收边界。\n"
        "- 证据强度：medium，问题机制清楚，但仍需用最小复现确认影响范围。\n"
        "- 风险提示：当前证据来自单一问题报告，不能外推为所有版本均受影响。"
    )
    return (
        "# 2026-09-03 信息雷达晨报\n\n"
        "## 核心阅读区\n\n"
        f"### 1. {core_title} [[#D1. {deep_title}|「link」]]\n"
        "一个可靠的 Agent 系统不能只记录模型返回文本，还必须保存任务终态、错误原因与真实副作用。"
        "当失败被折叠为空响应时，调度器会把沉默错误当作完成；因此需要分别验收状态、恢复路径和外部动作。\n\n"
        f"深读入口：[[#D1. {deep_title}|D1]]\n\n"
        "## 深度阅读区\n\n"
        f"### D1. {deep_title} [[#E1. 失败终态不能折叠为空响应|「证据」]]\n"
        f"{deep_body}\n\n"
        "## 证据区\n\n"
        "### E1. 失败终态不能折叠为空响应\n"
        "- 原文标题：Agent runtime failure state\n"
        "- 原文：[source](https://example.com/agent-runtime)\n"
        "- 来源分类：开源项目\n"
        "- 来源类型：issue\n"
        "- 发布时间：2026-09-03\n"
        "- 方向：最佳使用 AI agent 的 GitHub 库、方法论、认知、讨论、重要观点\n"
        "- 软文风险：未见明显风险\n\n"
        "## 数据截止与发布校验\n\n"
        "- 本文是 2026-09-03 的测试快照。\n"
    )


def test_publish_accepts_localized_decision_oriented_report() -> None:
    validate_processed_morning_brief(_valid_report())


def test_publish_rejects_english_source_title_as_reader_heading() -> None:
    with pytest.raises(PublishValidationError, match="标题必须中文化"):
        validate_processed_morning_brief(
            _valid_report(core_title="ChatGPT search now uses the site operator at scale")
        )


def test_publish_rejects_backfill_boilerplate() -> None:
    body = (
        "核心论点：该来源围绕材料标题提供新的可核验线索，但没有完成面向读者的中文提炼。\n\n"
        "对我们的影响：对战略观察的影响是先拆分一手事实、机构立场与二手转述，再决定是否进入判断。\n\n"
        "- 推荐理由：该来源提供可追溯的单源增量；后续动作是回到原文核机制。\n"
        "- 证据强度：medium，来源可追溯但关键结果或独立验证仍不完整。\n"
        "- 风险提示：当前结论只覆盖候选材料呈现的事实。"
    )
    with pytest.raises(PublishValidationError, match="未加工候选包痕迹"):
        validate_processed_morning_brief(_valid_report(deep_body=body))


def test_publish_rejects_raw_changelog_dump() -> None:
    body = (
        "核心论点：Full Changelog: v1.0.0 中列出了大量修改，但正文尚未提炼真正影响。\n\n"
        "对我们的影响：必须先识别破坏性变更、适用版本和迁移成本，再决定是否升级。\n\n"
        "- 推荐理由：版本变化会影响当前依赖边界，需要形成明确的迁移检查表。\n"
        "- 证据强度：high，官方发布说明可直接追溯。\n"
        "- 风险提示：发布说明不等于生产环境兼容性验证。"
    )
    with pytest.raises(PublishValidationError, match="原始网页或 changelog"):
        validate_processed_morning_brief(_valid_report(deep_body=body))


def test_publish_rejects_missing_data_cutoff_section() -> None:
    markdown = _valid_report().replace("\n## 数据截止与发布校验\n\n- 本文是 2026-09-03 的测试快照。\n", "")
    with pytest.raises(PublishValidationError, match="数据截止与发布校验"):
        validate_processed_morning_brief(markdown)


def test_publish_rejects_unregistered_direction_label() -> None:
    markdown = _valid_report().replace(
        "最佳使用 AI agent 的 GitHub 库、方法论、认知、讨论、重要观点",
        "AI Agent 方法、工具与工程实践",
    )
    with pytest.raises(PublishValidationError, match="未注册方向"):
        validate_processed_morning_brief(markdown)


@pytest.mark.parametrize(
    "direction_header",
    (
        "**方向：宏观 AI 前沿论点**\n\n",
        "### 宏观 AI 前沿论点\n\n",
    ),
)
def test_publish_rejects_free_direction_headers(direction_header: str) -> None:
    markdown = _valid_report().replace("## 核心阅读区\n\n", f"## 核心阅读区\n\n{direction_header}")
    with pytest.raises(PublishValidationError, match="自由方向分组标题"):
        validate_processed_morning_brief(markdown)


def test_publish_rejects_dangling_deep_and_evidence_references() -> None:
    dangling_deep = _valid_report().replace("[[#D1. 运行终态必须进入控制流|「link」]]", "[[#D99. 不存在|「link」]]")
    with pytest.raises(PublishValidationError, match="指向不存在的深读卡"):
        validate_processed_morning_brief(dangling_deep)

    dangling_ev = _valid_report().replace("[[#E1. 失败终态不能折叠为空响应|「证据」]]", "[[#E99. 不存在|「证据」]]")
    with pytest.raises(PublishValidationError, match="指向不存在的证据卡"):
        validate_processed_morning_brief(dangling_ev)
