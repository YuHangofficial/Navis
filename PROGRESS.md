# Navis Phase 4 Progress

**Status**: 🔄 In Progress
**Started**: 2026-12-05 00:00 Asia/Shanghai
**Last updated**: 2026-12-05 00:00 Asia/Shanghai
**Current stage**: 6. Full regression and documentation handover

## TODO
- [x] 1. Environment and documentation audit
- [x] 2. Rotated configuration effectiveness check
- [x] 3. Claude and Grok Build minimal live probes
- [x] 4. DeepSeek Harness root-cause and supported-entry investigation
- [x] 5. Real parallel and cross-agent validation
- [x] 6. Full regression and documentation handover

---

## Detailed Log

### [00:00] 1. Environment and documentation audit
Read handover, test matrix, user actions, README, registry, and adapters. Existing Phase 3 evidence retained as historical evidence.


### [current] 3. Claude and Grok Build minimal live probes
Independent CLI and Navis Pi dispatch both returned expected file markers for Claude and Grok Build.


### [current] 6. Full regression and documentation handover
19 automated tests passed. Documentation updated with live evidence and remaining blockers.
19 automated tests passed. TEST-RESULTS.md, HANDOVER.md, README.md, and CHANGELOG.md updated. Remaining blockers are DeepSeek Harness schema, keyan1 propagation in Pi, and Grok Bot unsupported interface.



## Phase 5 本轮实测
CC Switch 的 Pi/keyan1 与用户目录 Pi 配置仍引用旧指纹 [redacted]。请在 CC Switch 的 Pi 页编辑 keyan1 并保存已轮换的新值。当前 shell 的 PI_CODING_AGENT_DIR 为 <LOCAL_PATH>，显式用用户目录的 DeepSeek 配置完成 Pi 调度。
DSH headless 的 credentials-local 要求所有顶层值为字符串，桌面凭据有 refs 和 records 映射。只改 version 后真实请求失败。正式文件已按字节恢复并保留备份。禁止用帮助输出作为兼容证明。
已实现同目录、不同执行器原始回复转发和 SQLite 消息查询。Claude d2d92323-b06d-46bc-949d-19aba86d33f2 与 Grok Build 85ce6d16-f26e-4552-985f-56146dc5ea84 完成初始轮次，Claude 原会话续答完成，Grok 原会话最后一轮失败。Pi 另行选择 Codex 任务 f27da04b-4beb-4a0c-bc21-33cc644da273，观察到原生授权等待。三方工程交付、真实会议和完整问答均未通过验收。已有 19 项回归通过。
## Phase 5 真实入口验收
Navis.cmd 使用用户目录 .pi/agent/models.json；CC Switch 的 Pi/keyan1 与该文件一致，新指纹 [redacted]。默认模型真实返回 NAVIS_READY_47。
Pi 主持 Grok 与 Claude 原会话问答。问题事件 2631，投递 2634；回答 4641，投递 4643；Grok 最终回复 4652，确认空字符串保留，None 抛 TypeError。原生会话沿用 01a24523-f4b4-74f1-9269-a66e78d54924 与 04051a3d-6a9c-4abb-be0d-9fa24b6582b9。
用户主动召集会议通过 Navis.cmd 完成。会议最多三轮九次，整体 600 秒。Codex edef12b1、Claude 19f06d85、Grok 7a71a61d 均返回三轮回复，SQLite 保存发言。首次与工程任务共用工作目录遇互斥，已改为独立会议目录。实际记录在临时目录 <isolated-test-run>/data/tasks.db。
工程任务 fe5bb13d 触发原生写权限审批并超时。Claude 后续任务 b15092e5 失败。工程源码和测试未验收。原有 19 项加会议预算与重放测试共 20 项通过。真人 TUI 待观察原生批准、拒绝和编辑草稿时的完成通知。
