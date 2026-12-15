# Info Radar

Info Radar v0 是一个本地优先的手动决策雷达。它读取候选源池和手工导入材料，去重、评分、按七个方向分组，并生成 staging 候选包。

仓库只归档服务代码、源注册表、测试、前端读者页和运维脚本；真实 token、已发布 JSON、阅读行为日志、候选包和业务日报都留在本机 `.env` 或 `.info_radar/`，不会提交到 git。

正式日报不由 `run` 直接生成。日报必须经过 Codex/LLM/人工二次加工后，再用 `publish` 写入本机配置的输出目录。正式加工必须遵守 `config/processing_prompt.md`；它定义中文化、可读性和反套话质量门。若本机存在 gitignored 的 `.info_radar/judgment_context.md`（可参考 `config/judgment_context.example.md`），加工器会以它作为最高优先级判断上下文，决定相关性筛选、「对我们的影响」落点与术语口径，避免把私有产品规划提交到公开仓库。

## Bootstrap

在新机器上拉起相似服务：

```bash
git clone https://github.com/PaulOctopusZLWB/dailyinfo.git info_radar
cd info_radar
uv sync --dev
cp .env.example .env
uv run info-radar web --host 127.0.0.1 --port 8787
```

如果要承载局域网读者页：

```bash
./ops/bin/run-web.sh
```

默认读者页读取 `.info_radar/published/*.json`。业务日报、真实 token 和已发布内容需要在每台机器上单独配置或同步，不属于本仓库内容。

## Run

```bash
uv run info-radar run --date 2026-07-01
```

这会写入：

- `.info_radar/staging/2026-07-01-candidates.md`
- `.info_radar/staging/2026-07-01-candidates.json`

`run` 默认保留最近 15 天抓取窗口，但会用本机 `.info_radar/radar.sqlite` 排除目标日期之前已进入候选链路的材料，避免连续日报重复同一信息。

加工后的 Markdown 才能发布到 Obsidian：

```bash
uv run info-radar validate --date 2026-07-01 --final-file path/to/processed.md
uv run info-radar publish --date 2026-07-01 --final-file path/to/processed.md --output-dir "$INFO_RADAR_OUTPUT_DIR"
```

`publish` 会校验正式晨报格式：

- 必须包含 `## 核心阅读区`、`## 深度阅读区` 和 `## 证据区`，顺序不能颠倒。
- 核心阅读区必须是中文加工稿，不能含 `初步核心论述`、`原始摘录`、`材料主张` 等候选包痕迹。
- 核心阅读区面向早晨快速阅读，只放加工后的重点判断；不设固定条数上限。
- 核心阅读区必须在每个方向内优先离散不同论点，不要把 8-10 个来源硬合并成一个大判断。
- 深度阅读区面向高价值源，一源一卡，提炼单个核心源的核心论述、推荐理由、证据强度和风险提示。
- 证据区只做回溯，保留原始 URL、来源类型、发布时间、软文风险和重复/聚类信息。
- 链接链路必须是 `核心阅读区 -> 深度阅读区 -> 证据区 -> 原文 URL`：核心标题用 `[[#D1. ...|「link」]]` 指向深读卡，深读标题用 `[[#E1. ...|「证据」]]` 指向证据卡。
- 每条核心判断最多显性关联 3 个深度阅读 D 卡；超过 3 个时必须拆成多个核心判断。
- C/D/E 三层用户可见标题必须是中文判断；英文原标题只放在证据区的 `原文标题` 字段。
- 禁止跨卡复用通用套话，也禁止把 changelog、HTML 或原始 Markdown 片段直接写入加工区。

只渲染手工导入、不做网络抓取：

```bash
uv run info-radar render --date 2026-07-01
```

解析单个手工导入文件：

```bash
uv run info-radar import --file imports/example.jsonl --source manual-cn
```

抓取单个源并输出 JSON：

```bash
uv run info-radar fetch --source arxiv-ai
```

## Authenticated Sources

X 源默认不会抓取登录态内容，也不会从 Chrome 或浏览器 cookie 中抽取隐藏 token。推荐流程是：

1. 用 Chrome 登录 X Developer Console，进入 Project/App 的 `Keys and tokens`。
2. 复制官方 `Bearer Token`。
3. 在本机创建 `.env`，或直接在 shell 中 export：

```bash
cp .env.example .env
# 编辑 .env，把 token 写入 X_BEARER_TOKEN 或 TWITTER_BEARER_TOKEN
uv run info-radar fetch --source tnd-karpathy-twitter
```

CLI 会自动读取当前目录 `.env`，但不会覆盖已经在 shell 中 export 的环境变量。`.env` 已被 `.gitignore` 排除，不应提交真实 token。

## Web Reader

### 视觉预览与黑洞背景（2026-10-27）

前端仍为原生 HTML/CSS/JavaScript，由现有 FastAPI /assets 直接提供，无 Node 构建或新增运行依赖。共享变量在 web/design-tokens.css，偏好在 web/appearance.js。正文、生成规则、证据评价与服务端统计逻辑保持原有实现。

    uv sync --frozen --dev
    uv run info-radar web --host 127.0.0.1 --port 8791 \
      --reports-dir /path/to/published \
      --credentials-path /path/to/preview.env

只有读者入口，无账号系统。新读者根路径显示可立即进入的品牌页；已有匿名阅读标识、日期查询或内容锚点直接到达目标。链接格式：

核心卡片的每条关联深读是一个完整按钮，包含 D 编号、真实深读标题与“展开深读 →”。编号、标题和右侧操作共享同一点击与键盘目标；多个关联项逐条显示。缺失关联会显示明确的不可用状态。

读者页页头吸顶，日期、配置、主题与背景开关在下拉时仍可操作；导航与筛选随正文滚动。页头使用实底，并为内容定位保留滚动间距。

日期入口使用按月日历，只允许选择已发布日报；月份选择、最近 7 期与最新一期快捷入口替代完整日期长列表。日历支持方向键移动、Enter 选择与 Escape 关闭，左右日报翻页保持原行为。

    /?date=2026-10-27&view=core
    /?date=2026-10-27&view=deep#D1
    /?date=2026-10-27&view=evidence#E1
    /?date=2026-10-27&view=archive&q=2026-10

“静态背景”冻结当前画面，重新开启后从同一时间继续；系统减少动态效果会只绘制一帧。切换主题会在同一动画时刻重绘对应配色。只有 WebGL 不可用、编译失败或上下文丢失时，才使用由同一着色器生成的本地静帧。

复用组件：

    const background = new BlackholeBackground(host, {
      mode: "entrance", // 或 "reading"
      speed: 0.55, intensity: 2.1,
      warm: "#f6a12f", cool: "#247cff",
      position: [0.73, 0.5], scale: 1.16,
      resolution: 0.72, pixelRatio: 1.5, maxFPS: 30,
      paused: false,
    });
    background.update({mode: "reading", intensity: 0.5, paused: true});
    background.destroy(); // 卸载时释放 GPU、计时器与监听器

未传入的参数跟随模式默认值；更新为 undefined 可恢复默认值。阅读模式最多 18 帧/秒，低功耗设备最多 15 帧/秒；帧缓冲上限分别为 72 万与 30 万像素。隐藏页面、滚动离开页头或集中阅读时取消渲染调度。主题与背景偏好仅保存在本浏览器。

    PYTHONPATH=src .venv/bin/python -m pytest -q
    node --test tests/*.mjs

参考与使用范围见 web/THIRD_PARTY_NOTICES.md。本地预览不运行 ops/bin/update-hosted.sh 或安装常驻服务。生产更新按既有托管门执行，另行部署。

未安装常驻服务时，发布后的 JSON 默认写入 `.info_radar/published`。本机读者页启动方式：

```bash
uv run info-radar web --host 127.0.0.1 --port 8787
```

如果希望在本机临时挂着读者页，可以用项目脚本配合 `tmux`：

```bash
tmux new-session -d -s info-radar-web -c "$PWD" './ops/bin/run-web.sh'
```

`ops/bin/run-web.sh` 默认绑定 `0.0.0.0:8787`，但应用层只允许本机和 `10.0.0.0/8` 客户端访问：

```bash
INFO_RADAR_ALLOWED_CLIENT_NETS=127.0.0.0/8,::1/128,10.0.0.0/8 ./ops/bin/run-web.sh
```

常驻服务使用 launchd。安装器会把运行副本、凭据和已发布 JSON 放在
`~/Library/Application Support/InfoRadar`，避免 macOS 在重启登录后阻止后台进程读取 `Documents`：

```bash
./ops/bin/install-web-service.sh
```

安装后，CLI 会从运行目录读取共享凭据，并把后续 `publish` 的网页 JSON 默认写到常驻服务目录。
代码或前端更新后重新运行安装器即可同步运行副本并重启服务。

当前服务地址：

`http://127.0.0.1:8787/`

内网访问地址示例：

`http://<this-machine-lan-ip>:8787/`

### Mac mini 托管与笔记拉取

托管节点使用 `ops/bin/update-hosted.sh` 在干净工作区内执行 fast-forward 更新、冻结依赖同步、LaunchAgent 安装和健康检查。首次迁移可用 `--no-pull` 验证已同步的本地提交：

```bash
./ops/bin/update-hosted.sh --no-pull
```

笔记本不运行采集或 Web 服务，只从托管节点拉取 `信息雷达/` 输出。复制 `config/remote_host.env.example` 到 `~/.config/info-radar/remote.env`，按当前主机名或 IP 修改 `INFO_RADAR_REMOTE_HOST`，然后运行：

```bash
./ops/bin/pull-obsidian-from-host.sh
```

脚本不删除本地文件；覆盖前的版本保存在 Vault 内 `.info-radar-pull-backups/`。可先用 `--dry-run` 验证。主机 IP 变化时只需更新 `remote.env`，无需修改仓库脚本或 automation。

若需要把本机私有判断上下文 `.info_radar/judgment_context.md` 同步到托管节点（不经由公开 Git 仓库），运行：

```bash
./ops/bin/sync-context-to-host.sh --ssh-alias <host-alias>
```

读者页会记录匿名阅读行为，供维护者复盘信息质量；统计结果不会自动回写读者页推荐或内容排序。事件写入 `.info_radar/analytics/events.jsonl`，默认只保存匿名 session/visit、页面与卡片有效停留、深读和来源打开、筛选搜索，以及最多 120 字的划取摘要，不保存用户姓名或完整鼠标轨迹。`GET /api/analytics/recent?days=7` 仅允许本机访问，用于查看按真实活动日期聚合的访问、显式行为、热点和数据质量提示。

## v0 Boundaries

- 定时任务由 Codex automation 负责触发；`run` 和 `publish` 仍保持可手动复跑。
- `run` 和 `render` 只生成候选包，不写正式 Obsidian 日报。
- 写入 Obsidian 前必须经过 Codex/LLM/人工二次加工；未加工候选包不能直接发布。
- 不绕过平台权限、paywall、DRM 或付费社群限制。
- Bilibili、知识星球先走手工导入或预留入口；X 只通过官方 API token 抓公开时间线。
- 目标是每个方向最多 10 个候选；新增方向后候选包目标会按方向数动态计算，但质量优先于硬凑数量。
- 没有 LLM API key 也能运行；后续可把 LLM 接到摘要、方向分类和软文判断环节。
- 当前日报主输出是“核心观点/论述”和“推荐理由”，不是原始摘录列表。
- 当前核心阅读区是观点沉淀层：同方向内优先拆出不同机制链、不同证据类型和不同决策含义，每条最多显性关联 3 个深读证据。
- 当前候选包内置四段式 LLM 加工协议：`Evidence Extractor`、`Single Source Distiller`、`Ad / Bias Auditor`、`Morning Brief Renderer`。没有 LLM 时仍可手工按同一协议加工。
- 当前观点抽象是本地规则层：会清洗 HTML、抽取 claim 句、用中文结构说明推荐理由；正式发布前需要按三层晨报协议做人工或 LLM 二次加工。
- 网络抓取统一带 User-Agent，并对短时 SSL/超时失败做重试；失败源仍会显式写入日报。

## CLI 维护与观测命令

```bash
# 查看 30 天内每个信源的失败率、候选入围数与正式发布转化率
uv run info-radar audit-sources --days 30
uv run info-radar audit-sources --days 30 --only-issues

# 实时探活已启用信源（或单个源）的 HTTP 状态、bozo 解析与延迟，不写 staging
uv run info-radar check-sources
uv run info-radar check-sources --source rss-inductive-automation

# 低摩擦手工剪藏受限中文源（微信/知识星球/B 站/工控群）写入 imports/inbox.jsonl
uv run info-radar clip --url "https://example.com/post" --direction industrial_ai --note "核心结论与证据边界摘要"

# 也支持用结构化 JSON IR（按 candidate_id 关联）确定性渲染并发布
uv run info-radar publish --date 2026-11-27 --final-file path/to/brief.json --candidate-json .info_radar/staging/2026-11-27-candidates.json
```

每日托管执行包装脚本见 `ops/bin/run-daily-pipeline.sh`。

## Directions

- 宏观 AI 前沿论点（`macro_ai`）
- 时序模型、时序算法、时序认知、时序应用前沿（`temporal`）
- 工业控制软件 + AI 结合前沿（`industrial_ai`）
- 最佳使用 AI agent 的 GitHub 库、方法论、认知、讨论、重要观点（`ai_agents`）
- 面向人类的数字孪生（`human_digital_twin`）
- AI 时代的泛哲学讨论（`ai_philosophy`）
- 数据驱动的动力系统重建与系统辨识（`dynamical_systems`）
