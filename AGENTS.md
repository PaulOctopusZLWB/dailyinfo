# Info Radar 运行与投放契约

本规则适用于此项目的每日晨报、补报和故障恢复；中文内容仍严格遵守
`config/processing_prompt.md`。候选包不得直接发布。

## 日期与并发

- 第一次执行时固定 Asia/Shanghai 的 `run_date`。恢复已开始的采集、加工或发布时，沿用对应 `report_date`，不得悄悄改成恢复当天。
- 在任何部署、采集或发布前，以原子 `mkdir .info_radar/daily-publish.lock` 获取单任务所有权；在目录内写 owner.json，记录当前任务 id、run_date 与取得时间。mkdir 失败则先读取所有者，停止本次重复写入并报告冲突。不得因锁年龄长就删除它；只有确认所属任务已结束且无采集进程后才可清理。
- 所有退出路径释放本任务持有的锁；不得释放其他任务的锁。不得并行执行托管更新、共享 SQLite 采集或同日报发布。

## 缺报恢复

- 对照 `.info_radar/published`、`~/Library/Application Support/InfoRadar/published` 和 `/Users/paul/Documents/Obsidian/Supcon/信息雷达`，从最近连续成功日期次日到 run_date 检查全部缺失日期，按日期升序补齐。
- 已存在且完整一致的日报跳过。历史 Markdown 是事件快照，不覆盖正文。仅副本缺失时，从已通过质量验证的产物恢复缺失副本，并核对哈希。
- 若已有文件不一致，报告冲突，不用重新生成的内容覆盖历史快照。
- 补报只采用可核实且发布时间不晚于目标日的材料；未知日期淘汰。声明实际生成时间、历史窗口、滚动源缺失和页面后续编辑风险。日终回溯材料不能表述为当天 08:00 已知信息。

## 托管门与投放

- 沿用 `./ops/bin/update-hosted.sh` 托管门。沙箱 Git 元数据权限或本机代理隔离错误，可用同一配置经授权宿主路径重试；真实失败不得发布。
- publish 显式使用 `--output-dir /Users/paul/Documents/Obsidian/Supcon/信息雷达 --web-output-dir .info_radar/published`，之后同步常驻目录的同日期 JSON。
- 质量门、C→D→E→URL、frontmatter 和项目测试通过后，运行：
  `.venv/bin/python ops/bin/check-delivery.py --start <本轮最早补报日期> --end <run_date>`。
- 脚本必须退出 0；它检查所有日期三端文件、JSON 日期/方向、两份 JSON SHA-256、HTTP 健康和最新日期。`running`、HTTP 200 或更新工具的成功回执均不能单独证明投放成功。
- 失败必须明确报告“投放未完成”、缺失日期、错误位置及下一步；不可静默结束。恢复后重新核对实际文件，避免重做已完成步骤。
- 定时任务依赖宿主应用与模型网络可用；不把配置启用写成未来执行保证。每日 08:00 触发与当天投放完成是两个不同状态。
