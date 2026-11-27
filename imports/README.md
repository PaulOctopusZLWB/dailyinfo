# 手工导入与快速剪藏

`imports/` 用于 Bilibili、X、知识星球、微信公众号、工控群等不应绕过权限的受限平台。单条格式错误会被隔离记录为警告，不会中断整次 `run`。

## 快速剪藏（推荐）

```bash
uv run info-radar clip \
  --url "https://mp.weixin.qq.com/s/..." \
  --direction industrial_ai \
  --title "某流程工业 APC + AI 现场复盘" \
  --note "仅记录机制、数据口径与适用边界，不粘贴付费全文。"
```

## JSONL（`published_at`、`source_name`、`title` 缺省时自动补齐）

每行一个材料：

```json
{"title":"Agent workflow repo","url":"https://github.com/example/agent-workflow","source_name":"X 手工导入","published_at":"2026-06-30T08:00:00+08:00","content_or_excerpt":"摘录或你自己的摘要。","direction_hint":"ai_agents"}
```

## Markdown

```markdown
## B 站时序模型分享
url: https://www.bilibili.com/video/BVxxxx
source_name: Bilibili 手工导入
published_at: 2026-06-30T09:00:00+08:00
direction_hint: temporal

只放必要摘录或自己的摘要，不复制受限全文。
```
