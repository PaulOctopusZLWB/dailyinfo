import html
import re
from typing import Dict, Tuple

from info_radar.directions import DIRECTIONS
from info_radar.fetchers import _term_matches
from info_radar.models import ScoredItem


# Concept-grouped direction keywords: each concept tuple matches at most once per item.
DIRECTION_CONCEPTS: Dict[str, Tuple[Tuple[str, ...], ...]] = {
    "macro_ai": (
        ("frontier model", "frontier ai", "前沿"),
        ("foundation model", "大模型"),
        ("agi", "artificial general intelligence"),
        ("openai",),
        ("anthropic",),
        ("deepmind",),
        ("scaling law", "scaling"),
        ("model capability", "capability", "模型能力"),
        ("ai thesis", "范式", "产业判断"),
        ("ai governance", "ai policy", "ai safety"),
    ),
    "temporal": (
        ("time-series", "time series", "时间序列", "时序"),
        ("temporal", "temporal reasoning"),
        ("forecasting", "forecast", "预测"),
        ("time-series foundation", "tsfm", "timesfm", "chronos", "moirai"),
        ("multivariate time series", "irregular time series", "event sequence"),
        ("anomaly detection", "时序异常"),
        ("concept drift", "distribution shift", "non-stationary", "漂移检测", "非平稳"),
        ("test-time adaptation", "online adaptation", "测试时适配"),
        ("in-context forecasting", "zero-shot forecasting", "foundation forecasting"),
        ("causal discovery", "granger causality", "time delay", "时滞", "因果发现"),
        ("steady-state detection", "regime detection", "change-point", "稳态检测", "工况识别"),
        ("probabilistic forecasting", "conformal prediction", "uncertainty quantification", "置信区间"),
    ),
    "industrial_ai": (
        ("industrial ai", "industrial", "工业"),
        ("industrial control", "process control", "工控", "控制软件"),
        ("scada", "hmi"),
        ("dcs", "distributed control system"),
        ("manufacturing execution", "mes system"),
        ("apc", "advanced process control", "mpc", "model predictive control", "模型预测控制"),
        ("pid tuning", "pid control", "loop assessment", "pid 整定", "回路评估"),
        ("soft sensor", "virtual sensor", "inferential sensor", "软测量"),
        ("industrial ontology", "asset administration shell", "isa-95", "isa-106", "batch control", "工业本体"),
        ("data historian", "process historian", "time-series historian", "工业数据底座"),
        ("safety interlock", "alarm rationalization", "functional safety", "联锁保护"),
        ("air-gapped", "ot/it", "purdue model", "物理隔离", "网隔"),
        ("real-time optimization", "setpoint optimization", "process optimization", "工艺优化"),
        ("closed-loop control", "shadow mode", "闭环控制", "影子运行"),
        ("smart manufacturing", "manufacturing", "factory"),
        ("opc ua", "opc-ua"),
        ("edge ai", "edge computing"),
        ("industry 4.0", "iiot"),
        ("process engineering", "process industry", "流程工业", "工艺"),
        ("plc", "ics", "ot security"),
        ("digital twin factory", "industrial digital twin", "plant optimization"),
    ),
    "ai_agents": (
        ("agent", "agents", "agentic"),
        ("workflow", "agent workflow", "工作流"),
        ("tool calling", "function calling", "mcp", "model context protocol"),
        ("codex", "claude code", "coding agent"),
        ("multi-agent", "agent orchestration"),
        ("benchmark", "agent evaluation", "evals"),
        ("sandbox", "execution trace"),
        ("deterministic execution", "guardrail", "guardrails", "approval gate", "human-in-the-loop", "人工确认"),
        ("durable execution", "dag execution", "workflow engine", "checkpointing", "工作流引擎"),
        ("agent harness", "eval harness", "trajectory evaluation"),
        ("least privilege", "delegated permission", "audit trail", "权限边界"),
        ("open source repo", "code repository", "开源库"),
        ("方法论",),
    ),
    "human_digital_twin": (
        ("human digital twin", "personal digital twin", "cognitive digital twin", "数字孪生"),
        ("personal context", "个人上下文"),
        ("life os", "personal knowledge"),
        ("human model", "user modeling", "人类模型"),
        ("companion ai", "ai companion", "陪伴"),
        ("self-tracking", "quantified self", "personal data"),
        ("agent memory", "personal memory", "long-term memory", "episodic memory", "记忆"),
        ("人格", "second brain", "local-first"),
    ),
    "ai_philosophy": (
        ("philosophy", "philosophical", "哲学", "朴素哲学"),
        ("human-ai interaction", "human ai interaction", "human-machine interaction", "人机互动", "人机关系"),
        ("agency", "能动性", "主体性"),
        ("selfhood", "personhood", "自我"),
        ("meaning", "意义"),
        ("ethics", "ai ethics", "伦理"),
        ("moral values", "human values", "ai alignment", "价值观"),
        ("consciousness", "machine consciousness", "意识"),
        ("anthropomorphism", "拟人"),
        ("phenomenology", "现象学"),
        ("emotional boundary", "情感边界"),
        ("attention economy", "human attention", "注意力"),
    ),
    "dynamical_systems": (
        ("dynamical system reconstruction", "dynamical systems reconstruction", "动力系统重建", "动力学重建"),
        ("system identification", "系统辨识"),
        ("state space reconstruction", "state-space reconstruction", "状态空间重建"),
        ("latent dynamics", "latent dynamical"),
        ("hidden state inference", "隐状态推断"),
        ("partial observations", "partially observed", "部分观测"),
        ("stochastic dynamics", "随机动力学"),
        ("nonlinear dynamics", "非线性动力学"),
        ("chaotic dynamics", "混沌动力学"),
        ("attractor reconstruction", "attractor geometry", "吸引子重建"),
        ("koopman", "koopman operator"),
        ("neural ode", "neural sde"),
        ("sindy", "sparse identification", "governing equations", "equation discovery"),
        ("reservoir computing",),
        ("mppi", "optimal control", "trajectory optimization", "最优控制"),
        ("physics-informed", "hybrid modeling", "grey-box", "机理混合"),
        ("step response", "transfer function", "阶跃响应", "传递函数"),
        ("state estimation", "kalman filter", "state observer", "状态估计"),
    ),
}

# Flattened export kept for backward compatibility with callers inspecting DIRECTION_KEYWORDS.
DIRECTION_KEYWORDS = {
    direction_id: [term for concept in concepts for term in concept]
    for direction_id, concepts in DIRECTION_CONCEPTS.items()
}

DIRECTION_HINT_BONUS = 24.0
CONCEPT_MATCH_POINTS = 12.0
TITLE_MATCH_BONUS = 4.0
MAX_KEYWORD_SCORE = 48.0

AD_KEYWORDS = [
    # Chinese promo / course / PR signals
    "限时",
    "训练营",
    "报名",
    "购买",
    "课程",
    "优惠",
    "折扣",
    "加微信",
    "私信",
    "广告",
    "赞助",
    "咨询",
    "白皮书下载",
    # English promo / webinar / PR signals
    "sponsored",
    "register now",
    "free webinar",
    "limited time offer",
    "book a demo",
    "press release",
    "partner content",
    "paid post",
    "sign up for our webinar",
]

CLAIM_MARKERS = [
    "we propose",
    "we introduce",
    "we show",
    "we find",
    "we demonstrate",
    "we evaluate",
    "this paper proposes",
    "this paper introduces",
    "this work",
    "our results",
    "提出",
    "发现",
    "证明",
    "显示",
    "认为",
    "主张",
    "验证",
]

EVIDENCE_BONUS = {
    "代码/开源项目": 16.0,
    "论文/研究": 16.0,
    "官方/产品更新": 15.0,
    "安全公告/漏洞通报": 12.0,
    "观点/转述": 12.0,
    "视频/社群讨论": 9.0,
    "社区议题/Issue": 4.0,
}

CVE_RE = re.compile(r"\bcve-\d{4}-\d+\b", re.IGNORECASE)


def score_item(item, source_priority: int = 50) -> ScoredItem:
    title_clean = clean_text(item.title).lower()
    body_clean = clean_text(item.content_or_excerpt).lower()
    text = f"{title_clean}\n{body_clean}"

    direction_scores: Dict[str, float] = {}
    for direction_id, concepts in DIRECTION_CONCEPTS.items():
        keyword_points = 0.0
        for concept in concepts:
            matched_body = any(_term_matches(term, text) for term in concept)
            if not matched_body:
                continue
            matched_title = any(_term_matches(term, title_clean) for term in concept)
            keyword_points += CONCEPT_MATCH_POINTS + (TITLE_MATCH_BONUS if matched_title else 0.0)
        keyword_points = min(keyword_points, MAX_KEYWORD_SCORE)
        hint_points = DIRECTION_HINT_BONUS if direction_id in item.direction_hints else 0.0
        direction_scores[direction_id] = keyword_points + hint_points

    primary_direction = _pick_primary_direction(direction_scores, item.direction_hints)

    ad_hits = [keyword for keyword in AD_KEYWORDS if _term_matches(keyword.lower(), text)]
    ad_penalty = 35.0 if len(ad_hits) >= 3 else 18.0 if ad_hits else 0.0

    corroborating = getattr(item, "corroborating_sources", ()) or ()
    distinct_sources = max(1, len(corroborating))
    corroboration_bonus = min(12.0, (distinct_sources - 1) * 4.0)

    evidence_type = infer_evidence_type(item)
    core_argument = extract_core_argument(item)
    evidence_bonus = EVIDENCE_BONUS.get(evidence_type, 10.0)
    score = (
        source_priority * 0.35
        + direction_scores[primary_direction]
        + evidence_bonus
        + corroboration_bonus
        - ad_penalty
    )

    return ScoredItem(
        source_id=item.source_id,
        source_name=item.source_name,
        source_type=item.source_type,
        title=item.title,
        url=item.url,
        published_at=item.published_at,
        content_or_excerpt=item.content_or_excerpt,
        direction_hints=item.direction_hints,
        cluster_id=item.cluster_id,
        duplicate_count=item.duplicate_count,
        item_kind=getattr(item, "item_kind", ""),
        corroborating_sources=corroborating,
        canonical_key=getattr(item, "canonical_key", ""),
        primary_direction=primary_direction,
        score=round(max(score, 0.0), 2),
        evidence_type=evidence_type,
        ad_risk=_ad_risk_label(ad_hits),
        core_argument=core_argument,
        recommendation_reason=_recommendation_reason(item, primary_direction, evidence_type, bool(ad_hits)),
        direction_scores=direction_scores,
    )


def _pick_primary_direction(direction_scores: Dict[str, float], direction_hints: Tuple[str, ...]) -> str:
    max_score = max(direction_scores.values(), default=0.0)
    if max_score <= 0:
        for hint in direction_hints:
            if hint in DIRECTIONS:
                return hint
        return "macro_ai"

    def rank(direction_id: str) -> Tuple[float, int, int]:
        in_hints = 1 if direction_id in direction_hints else 0
        hint_rank = -direction_hints.index(direction_id) if in_hints else -99
        return (direction_scores[direction_id], in_hints, hint_rank)

    return max(direction_scores, key=rank)


def infer_evidence_type(item) -> str:
    item_kind = getattr(item, "item_kind", "")
    url_lower = (item.url or "").lower()
    content_lower = clean_text(f"{item.title} {item.content_or_excerpt}").lower()

    if item_kind == "issue" or (item.source_type == "github" and "/issues/" in url_lower):
        return "社区议题/Issue"
    if (
        "ics-advisories" in url_lower
        or "cisa ics" in content_lower
        or CVE_RE.search(content_lower) is not None
        or "工控漏洞" in content_lower
        or "工业漏洞" in content_lower
    ):
        return "安全公告/漏洞通报"
    if item.source_type == "github" or item_kind == "release" or "github.com/" in url_lower:
        return "代码/开源项目"
    if (
        item.source_type in {"arxiv", "openalex"}
        or "arxiv.org/" in url_lower
        or "doi.org/" in url_lower
        or _term_matches("preprint", content_lower)
        or _term_matches("arxiv", content_lower)
        or "论文" in content_lower
    ):
        return "论文/研究"
    if re.search(r"\b(repo|repository)\b", content_lower):
        return "代码/开源项目"
    if item.source_type in {"bilibili", "x", "zsxq", "manual", "reddit"}:
        return "视频/社群讨论"
    if any(
        _term_matches(token, content_lower)
        for token in ("official", "release", "changelog", "announcing", "introducing", "公告", "发布")
    ):
        return "官方/产品更新"
    return "观点/转述"


def _ad_risk_label(ad_hits) -> str:
    if len(ad_hits) >= 3:
        return "明显推广"
    if ad_hits:
        return "弱推广"
    return "未见明显推广"


def extract_core_argument(item) -> str:
    title = clean_text(item.title)
    body = clean_text(item.content_or_excerpt)
    sentence = pick_claim_sentence(body) or title
    if sentence == title:
        argument = f"核心论述：这条材料围绕「{title}」提出了一个值得跟踪的方向。"
    elif contains_cjk(sentence):
        argument = f"核心论述：{sentence}"
    else:
        argument = f"核心论述：围绕「{title}」，材料主张：{sentence}"
    return compact(argument, 260)


def pick_claim_sentence(text: str) -> str:
    sentences = split_sentences(text)
    if not sentences:
        return ""
    for sentence in sentences:
        lower = sentence.lower()
        if any(marker in lower for marker in CLAIM_MARKERS):
            return sentence
    return sentences[0]


def split_sentences(text: str):
    normalized = clean_text(text)
    if not normalized:
        return []
    parts = re.split(r"(?<=[.!?。！？])\s+", normalized)
    return [part.strip() for part in parts if len(part.strip()) >= 20]


def clean_text(text: str) -> str:
    unescaped = html.unescape(text or "")
    without_tags = re.sub(r"<[^>]+>", " ", unescaped)
    return re.sub(r"\s+", " ", without_tags).strip()


def contains_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text))


def compact(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


def _recommendation_reason(item, direction_id: str, evidence_type: str, has_ad_risk: bool) -> str:
    direction_label = DIRECTIONS[direction_id]
    novelty = infer_novelty_signal(item)
    reason = f"值得推荐：它与「{direction_label}」直接相关，{novelty}，证据类型为{evidence_type}"
    if has_ad_risk:
        reason += "；含推广信号，已降权"
    return reason + "。"


def infer_novelty_signal(item) -> str:
    text = clean_text(f"{item.title}\n{item.content_or_excerpt}").lower()
    if any(token in text for token in ["benchmark", "evaluat", "bench", "测评", "评估"]):
        return "提供了可比较的评测或 benchmark 线索"
    if any(token in text for token in ["release", "changelog", "version", "发布", "更新"]):
        return "对应新的产品、版本或项目更新"
    if any(token in text for token in ["we propose", "introduce", "提出", "新方法"]):
        return "包含新的方法、框架或问题表述"
    if item.source_type == "github":
        return "来自可落地验证的开源实现或 release 更新"
    if item.source_type in {"arxiv", "openalex"}:
        return "来自近期论文，适合作为前沿假设输入"
    return "相对现有源池有新的事实或论述增量"
