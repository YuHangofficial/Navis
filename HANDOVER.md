# 司南 Phase 3 交接 · 2026-12-05

双击 Navis.cmd。已通过的 Codex 任务下达、追加、查询、取消和完成消息均可在司南中处理。Pi 负责理解自然语言和选择执行者。SQLite 保存任务、依赖、审批、分类、来源和状态，独立于 Pi 的对话记录。

| 执行者 | 启动与结果 | 续接 | 取消 | 原生审批 | 当前状态 |
|---|---|---|---|---|---|
| Codex | app-server 已实测 | 已实测 | 已实测 | 批准回传有历史真实证据，TUI 与真人拒绝待验 | 可用 |
| Claude Code | stream-json 已启动 | CLI 支持 | 网关托管 | host 回调已实现，缺成功现场证据 | BLOCKED_EXTERNAL_SERVICE，HTTP 503 |
| Grok Build | headless 返回未登录 | CLI 支持 | 网关托管 | 暂无回传 | 等待用户登录 |
| Grok Bot | 无经验证的外部提交入口 | 未验证 | 未接入 | 未接入 | BLOCKED_UNSUPPORTED_INTERFACE |
| DeepSeek Harness | Node 启动本机 DSH headless，已真实运行到原生初始化 | 该入口每轮新建会话 | 网关托管，缺真实验收 | 无回传 | 本地凭据格式与 CLI 不兼容 |

gateway.py 与 registry.py 管理任务认领、前置依赖、取消、审批和注册。deepseek_adapter.py 封装已有 CLI。organization.py 按北京时间检索事件，记录用户对事项的处理选择。navis.mjs 负责自然语言工具和通知去重。privacy.py 加固了引号字段、重叠密钥和 Cookie 遮罩。独立审查发现的会话 ID、目录及提交 ID 持久化问题已增加校验。

真实验证中，司南自主选择 Codex，原任务返回 4727，新 Pi 进程续接得到 4729。随后它按数据库事实汇报昨日无记录、今天存在失败事项，并找回原计算。DSH 的文件读取任务在原生 credentials-local 启动阶段失败。当前没有成功的跨厂商独立审查。完整的 30 项矩阵、命令、任务 ID 与历史证据区分见 TEST-RESULTS.md。

普通 Codex 工作无需其他窗口。其他服务的登录、密钥轮换、DSH 版本恢复和真人体验测试集中在 USER-ACTIONS.md。网关使用本地用户权限；同一用户运行的其他可信程序可以访问其 SQLite 文件。新 Pi 会话可能再次呈现尚未确认的消息，严格恰好一次投递尚无保证。

只读核实 Personal Context 位于 D:/pac/PersonalAIContextPreview-v6，Git HEAD 为 a3e248b9510249804de2e0b8f61179ccb6a2087b，pac/mcp_server.py 提供 context_get_capabilities 和 context_get_profile。拟通过现有 MCP 接口在获得授权后读取个人长期上下文，组织任务和历史仍存 Navis。此次只读取接口定义和版本。

## Personal Context 客户端 · 2026-12-06

上面那段只覆盖了两个读取方法，不能再当作接口说明。司南现在按官方 0.2.0a1 的 14 个 Service 方法做客户端，配置和真实验收写在 PERSONAL-CONTEXT.md。项目记忆不在可调用接口里。v6 工作树、已发布预览目录和 12 月仍在使用的数据目录不是同一个库；在主人选定数据目录、启动服务，并单独授予一个 codex 或 claude-code 连接之前，不要读取真实画像。

下一次验收优先恢复一个独立执行者，重跑随机文件读取和 Codex 交付物独立审查，然后完成 TUI 批准、拒绝与输入中通知测试。现阶段 Windows 是实测环境，WSL 原生执行链路尚未验收。

## Phase 4 status · 2026-12-05

Claude Code and Grok Build are now live through Navis. Independent CLI probes and concurrent Navis file-read tasks returned expected markers. `cc-switch-deep-seek` has propagated a new Pi configuration [redacted configuration fingerprint]

## Phase 5 本轮实测
CC Switch 的 Pi/keyan1 与用户目录 Pi 配置仍引用旧指纹 [redacted]。请在 CC Switch 的 Pi 页编辑 keyan1 并保存已轮换的新值。当前 shell 的 PI_CODING_AGENT_DIR 为 D:/pi，显式用用户目录的 DeepSeek 配置完成 Pi 调度。
DSH headless 的 credentials-local 要求所有顶层值为字符串，桌面凭据有 refs 和 records 映射。只改 version 后真实请求失败。正式文件已按字节恢复并保留备份。禁止用帮助输出作为兼容证明。
已实现同目录、不同执行器原始回复转发和 SQLite 消息查询。Claude d2d92323-b06d-46bc-949d-19aba86d33f2 与 Grok Build 85ce6d16-f26e-4552-985f-56146dc5ea84 完成初始轮次，Claude 原会话续答完成，Grok 原会话最后一轮失败。Pi 另行选择 Codex 任务 f27da04b-4beb-4a0c-bc21-33cc644da273，观察到原生授权等待。三方工程交付、真实会议和完整问答均未通过验收。已有 19 项回归通过。
## Phase 5 真实入口验收
Navis.cmd 使用用户目录 .pi/agent/models.json；CC Switch 的 Pi/keyan1 与该文件一致，新指纹 [redacted]。默认模型真实返回 NAVIS_READY_47。
Pi 主持 Grok 与 Claude 原会话问答。问题事件 2631，投递 2634；回答 4641，投递 4643；Grok 最终回复 4652，确认空字符串保留，None 抛 TypeError。原生会话沿用 01a24523-f4b4-74f1-9269-a66e78d54924 与 04051a3d-6a9c-4abb-be0d-9fa24b6582b9。
用户主动召集会议通过 Navis.cmd 完成。会议最多三轮九次，整体 600 秒。Codex edef12b1、Claude 19f06d85、Grok 7a71a61d 均返回三轮回复，SQLite 保存发言。首次与工程任务共用工作目录遇互斥，已改为独立会议目录。实际记录在临时目录 <isolated-test-run>/data/tasks.db。
工程任务 fe5bb13d 触发原生写权限审批并超时。Claude 后续任务 b15092e5 失败。工程源码和测试未验收。原有 19 项加会议预算与重放测试共 20 项通过。真人 TUI 待观察原生批准、拒绝和编辑草稿时的完成通知。
