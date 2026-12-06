# 本机验收 · 2026-12-04

使用 Pi 1.8.0 的真实模型、项目扩展和本机执行器。结果可从司南查询。

| 场景 | 实测结果 |
|---|---|
| Pi 委派 | 一次 Pi 指令分别给 Codex 和 Claude 分配临时目录，返回独立任务 ID |
| Codex | 0.173.0-alpha.4.1，任务 24163241-f67b-4982-b048-b39c11c9338c 读出 NAVIS-codex-7319 并辨认 CRLF |
| 追加与重启 | 独立新 Pi 进程查询历史，向上述任务追加禁止再次读文件的问题，同一原生会话返回 7319 |
| 并行 | 两个真实 worker 在不同目录运行，Claude 运行期间 Codex 已完成 |
| Claude Code | 2.1.330，默认线路任务 dab7c521-8b34-4c82-94ab-f0f39d9d3729 返回 503；本机 deepseek 配置任务 f7d6750a-4cc2-4a2b-bbd4-ad916f20ac57 返回 401 |
| Grok Build | 1.0.70，真实 headless 请求返回 401，无有效登录上下文 |
| Grok Bot | 独立 Electron 桌面产品 1.3.0，安装在 D:/LeStoreDownload/Grokbot/Grok Bot。本次未验证到受支持的外部会话控制接口，网关禁用执行 |
| 无窗口切换 | 已通过的场景全部使用 Pi 无头入口，无需打开执行器窗口 |

交互 TUI 主动通知、取消的竞态行为、授权往返和外部既有会话接管均未通过现场验收。跨 Agent 成功审查也未取得交付物。
Claude school 配置的独立任务 053756b9-6720-4c7b-8b02-1896d62f0a67 最终返回 HTTP 502，网关报告 upstream access forbidden。

## Phase 2 · 2026-12-05

真实调用使用独立 NAVIS_DATA，分别是 %TEMP% 下 navis-phase2-live、navis-phase2-notify、navis-phase2-online 和 navis-phase2-crash。任务 ID 保存在各目录 tasks.db 中。以下缩写是 ID 的唯一前缀。

| ID | 状态 | 实测命令或证据 |
|---|---|---|
| T01 | PASS | Navis.cmd -p 发出 237×19 心算任务，ae268941 返回 4503。读取 package.json 的另一任务 439d2c38 触发原生审批。 |
| T02 | BLOCKED | claude -p 'Reply NAVIS_OK only' --output-format json 和 Pi 任务 b656f72b 均返回 503。其他两条线路此前分别返回认证失败与上游拒绝。 |
| T03 | BLOCKED | grok -p 'Reply NAVIS_OK only' --output-format streaming-messages-json，Pi 任务 759583f5，终态 failed，原文 Not signed in。运行 grok login --device-auth 完成账户授权后再验收。 |
| T04 | BLOCKED | 本机 Grok Bot.exe 产品版本 1.3.0.0，本轮未验证受支持的外部消息控制通道。BLOCKED_UNSUPPORTED_INTERFACE。 |
| T05 | PASS | 439d2c38 等待原生决定期间，独立目录中的 b656f72b 与 759583f5 均有执行器真实事件。 |
| T06 | PASS | 新 Pi 用 send_message 将 ae268941 上轮结果加一，返回 4504。 |
| T07 | PASS | 独立 Navis.cmd -p 进程找回上轮任务，原生 thread 01a24439-4d13-7721-9591-2ba706c3502a。 |
| T08 | PASS | 先启动 python test_notification_live.py，后分配 d0187786，在线 Pi RPC 实际发出自定义 message_end，seq=2，completed。 |
| T09 | PASS | ae268941 离线完成，再运行 python test_notification_live.py，新的 Pi 在无输入时收到 seq=2。 |
| T10 | BLOCKED | 用户在本开发对话批准后，网关向请求 28cc456d 回传 accept。Codex 执行 Select-String，报告 Pi 1.8.0，退出码 0。Pi 自身选择框的人手操作仍待验证。 |
| T11 | BLOCKED | 尚无独立的真实拒绝样本。 |
| T12 | PASS | 对 ba2513e7 连续调用两次 cancel_task，终态 cancelled。Windows 进程树回收另见 T16。 |
| T13 | NOT_TESTED | 已验证结束后取消保持 completed，以及运行时重复取消。尚未确定性复现完成和取消在同一刻交错。 |
| T14 | BLOCKED | Pi 用 review_of 建立独立 Claude 审查任务 b8fd992b，源任务 ae268941、回复序号 19。Claude 重试后返回 HTTP 503。 |
| T15 | PASS | 本机已知配置值离线扫描及脱敏回归，范围见 SECURITY.md。历史密钥仍需轮换。 |
| T16 | PASS | f1b0a858 运行中对其专属 worker 执行 Stop-Process，确认子进程 49384 已退出。重启网关查询，心跳超时后为 unknown。 |

单元测试单独执行 python -m unittest -v test_privacy，共 2 项通过。真实消息验收使用 Pi RPC 交互入口，未验证人在 TUI 编辑半行文字时的视觉体验。崩溃发生在通知投递与确认之间仍可能重报。Claude 流式 host 审批路径未获端到端成功，当前验证过的 503 网关样本来自旧 print 调用。成功终态仅表示原生轮次正常结束，具体交付物仍需核对。新 Codex 只读沙箱在本机读取文件受到 package identity 限制。


## Phase 3 · 2026-12-05 · 本轮矩阵

真实 Pi 与 Worker 验收使用 %TEMP%/navis-p3-ab29c081-29e4-499e-ae5e-824e8c248f9b。以下 A、B、C 分别表示 Codex f74848f9-feb8-45af-8314-915f66276342、DeepSeek 0dedc6c5-394f-489e-aded-9d9605d5388d、Codex a59cd604-9761-4a50-a18d-e707ecf21e75。单元与协议模拟使用自动生成的临时任务。历史证据明确标记为上轮。

| 编号 | 状态 | 类型、操作、执行者、证据及限制 |
|---|---|---|
| T01 | PASS | 真实 Pi。Navis.cmd -p 要求自主委派 163×29，A 得 4727。 |
| T02 | BLOCKED | 真实 Claude 独立 CLI，claude -p 最小请求退出 1、HTTP 503。上轮 Pi 链路同样返回 503。 |
| T03 | BLOCKED | 真实 Grok Build，grok -p 最小请求退出 1，明确 Not signed in。 |
| T04 | BLOCKED | 本机桌面安装、官方产品入口调查，未确认 Grok Bot 受支持的外部会话接口。 |
| T05 | BLOCKED | 真实 Pi 委派 DSH 读取临时 proof.txt。B 的原生插件初始化失败，退出 1，无文件原文。 |
| T06 | NOT_TESTED | 上轮已观察两个不同执行器交叠运行，本轮未取得两个不同执行器同时成功交付的证据。 |
| T07 | PASS | 真实 Pi，send_message 让 A 使用上轮结果再加二，返回 4729。 |
| T08 | PASS | 独立新 Navis.cmd -p 进程续接 A。原生会话 01a24449-59c2-7cd3-a16d-a5558ad7817a。 |
| T09 | PASS | 上轮在线真实 Pi 与任务 d0187786；本轮 test_notifications 再验 Pi 消费，但事件来自测试数据。 |
| T10 | PASS | python test_notification_live.py，真实 Pi 收到离线完成的 A，seq=3。 |
| T11 | PASS | python -m unittest test_notifications，真实 Pi RPC＋模拟任务，注入后确认前强杀进程，重开同一保存会话，消息一条、确认成功。新会话可能重报。 |
| T12 | PASS | 上轮真人从开发对话授权，Codex 439d2c38 原生回传 accept 后返回 1.8.0。本轮仅以模拟执行器验证回传。 |
| T13 | BLOCKED | 需要真人拒绝，无本轮真实原生拒绝样本。 |
| T14 | BLOCKED | 真人 Pi TUI 审批，步骤见 USER-ACTIONS.md。 |
| T15 | PASS | 临时库，test_cancel_wins_pending_completion_and_approval，验证取消后审批失效。 |
| T16 | PASS | 真实 Codex C，gateway.py cancel_task，running → cancelled。进程树回收沿用上轮 PID 实测。 |
| T17 | PASS | test_lifecycle 两种提交顺序，先持久化的取消或完成决定终态；为确定性事务测试。 |
| T18 | PASS | 上轮强杀 f1b0a858 的 worker 后子进程退出，网关重启报告 unknown。本轮未重新进行该破坏性注入。 |
| T19 | BLOCKED | 上轮真实 Claude 审查任务 b8fd992b 返回 503，本轮独立请求仍为 503。 |
| T20 | BLOCKED | DSH B 在启动时失败，未产生独立意见。 |
| T21 | PASS | A 的用户提示未指定执行者，真实 Pi 选择 Codex 并返回可核对结果。 |
| T22 | PASS | test_lifecycle 验证父任务完成放行、失败阻塞和无效依赖事务回滚。 |
| T23 | PASS | 真实 Pi，Navis.cmd -p 请求昨日汇报，隔离数据库昨天无工作。单元覆盖昨天非空及日期边界。 |
| T24 | PASS | 同一次 Pi 请求查到今天 B 读取文件失败，无后续处理记录。 |
| T25 | PASS | 同一次 Pi 请求以「前面计算 163 的任务」检索，正确回答 Codex、4727、4729。 |
| T26 | PASS | python -m unittest test_privacy，字段、引号转义、前缀重叠、数据库与异常输出回归。扫描范围见 SECURITY.md。 |
| T27 | NOT_TESTED | 已独立审查输入校验、审批绑定与敏感信息持久化。网关运行于同一 Windows 用户信任边界，未验证同账户恶意进程隔离。 |
| T28 | PASS | Windows 通过 Navis.cmd 启动真实 Pi 完成 A、历史检索与 B 的分派。 |
| T29 | BLOCKED | 尚需真人在编辑未提交文字时观察通知及草稿，见 USER-ACTIONS.md。 |
| T30 | PASS | gateway.py list_agents 对五项返回协议、路径、续接能力及历史状态。DSH 注册和执行入口的单元测试通过。 |

本次 python -m unittest discover -v 共 19 项通过。按测试文件分别为适配器 3 项、生命周期 8 项（含脚本子进程协议模拟）、真实 Pi RPC 与合成事件崩溃恢复 1 项、组织记录 3 项、隐私 4 项。真实供应商推理、独立 CLI 诊断和真人验收单列在上表。矩阵中标明沿用的上轮结果不计为本轮重跑。

## Phase 4 live verification · 2026-12-05

| Check | Result | Evidence |
|---|---|---|
| Rotated `cc-switch-deep-seek` propagation | PASS | `<USER_HOME>\.pi\agent\models.json`, provider `cc-switch-deep-seek`, [redacted configuration fingerprint]
| `keyan1` propagation | BLOCKED | The same Pi file still reports [redacted configuration fingerprint]
| Claude independent CLI | PASS | One-shot request returned the expected marker. |
| Claude through Navis | PASS | Isolated task read `navis-phase4-live-proof.txt` and returned `NAVIS_PHASE4_CLAUDE_FILE_OK`. |
| Grok Build independent CLI | PASS | One-shot request returned the expected marker. |
| Grok Build through Navis | PASS | Isolated task read `navis-phase4-grok-proof.txt` and returned `NAVIS_PHASE4_GROK_FILE_OK`. |
| Claude and Grok Build parallel through Navis | PASS | Two independent Navis processes and work directories returned their respective markers concurrently. |
| DeepSeek Harness | BLOCKED | Headless initialization rejects `.credentials.yaml` because top-level `version` is numeric `1`; the installed credentials parser requires a string. No model request was made. |
| Automated regression | PASS | `python -m unittest discover -v`, 19 tests passed. |

The Phase 4 live checks did not modify authentication files, call the DeepSeek API, or test Grok Bot through GUI automation. Grok Bot remains `BLOCKED_UNSUPPORTED_INTERFACE`.

## Phase 5 本轮实测
CC Switch 的 Pi/keyan1 与用户目录 Pi 配置仍引用旧指纹 [redacted]。请在 CC Switch 的 Pi 页编辑 keyan1 并保存已轮换的新值。当前 shell 的 PI_CODING_AGENT_DIR 为 D:/pi，显式用用户目录的 DeepSeek 配置完成 Pi 调度。
DSH headless 的 credentials-local 要求所有顶层值为字符串，桌面凭据有 refs 和 records 映射。只改 version 后真实请求失败。正式文件已按字节恢复并保留备份。禁止用帮助输出作为兼容证明。
已实现同目录、不同执行器原始回复转发和 SQLite 消息查询。Claude d2d92323-b06d-46bc-949d-19aba86d33f2 与 Grok Build 85ce6d16-f26e-4552-985f-56146dc5ea84 完成初始轮次，Claude 原会话续答完成，Grok 原会话最后一轮失败。Pi 另行选择 Codex 任务 f27da04b-4beb-4a0c-bc21-33cc644da273，观察到原生授权等待。三方工程交付、真实会议和完整问答均未通过验收。已有 19 项回归通过。
## Phase 5 真实入口验收
Navis.cmd 使用用户目录 .pi/agent/models.json；CC Switch 的 Pi/keyan1 与该文件一致，新指纹 [redacted]。默认模型真实返回 NAVIS_READY_47。
Pi 主持 Grok 与 Claude 原会话问答。问题事件 2631，投递 2634；回答 4641，投递 4643；Grok 最终回复 4652，确认空字符串保留，None 抛 TypeError。原生会话沿用 01a24523-f4b4-74f1-9269-a66e78d54924 与 04051a3d-6a9c-4abb-be0d-9fa24b6582b9。
用户主动召集会议通过 Navis.cmd 完成。会议最多三轮九次，整体 600 秒。Codex edef12b1、Claude 19f06d85、Grok 7a71a61d 均返回三轮回复，SQLite 保存发言。首次与工程任务共用工作目录遇互斥，已改为独立会议目录。实际记录在临时目录 <isolated-test-run>/data/tasks.db。
工程任务 fe5bb13d 触发原生写权限审批并超时。Claude 后续任务 b15092e5 失败。工程源码和测试未验收。原有 19 项加会议预算与重放测试共 20 项通过。真人 TUI 待观察原生批准、拒绝和编辑草稿时的完成通知。

## Personal Context 客户端

自动化测试伪造 14 个 Service 方法，或使用临时 SQLite。不连接真实 Personal Context，不读取用户目录 `.navis/tasks.db`，不使用预览钥匙。真实验收尚未进行，步骤见 PERSONAL-CONTEXT.md。
